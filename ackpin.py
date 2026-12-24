"""Track which consumers have acknowledged the current content of a shared file."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

__version__ = "0.2.0"
CONFIG = "ackpin.json"
LOCK = "ackpin.lock.json"
PENDING = ".ackpin.tmp"
MAX_BYTES = 8 * 1024 * 1024
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
SHA = re.compile(r"[0-9a-f]{64}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identifier(value):
    require(isinstance(value, str) and ID.fullmatch(value), "invalid ID")
    return value


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def validate_path(name):
    require(isinstance(name, str) and name.casefold() not in (CONFIG, LOCK, PENDING),
            "expected a source path, not an Ackpin control file")
    for part in name.split("/"):
        require(part not in ("", ".", "..") and part.casefold() != ".git"
                and not part.endswith((" ", "."))
                and not re.search(r'[\\:*?"<>|]', part) and part.isprintable()
                and not re.fullmatch(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?', part, re.I),
                "invalid source path")


def read(root, name):
    """Read a regular file below a trusted root without following linked entries."""
    path = root
    for part in name.split("/"):
        path = path / part
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "symlinks and reparse points are not supported")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "expected a regular unlinked file")
    require(info.st_size <= MAX_BYTES, "file exceeds 8 MiB")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "file exceeds 8 MiB")
    return data


def document(root, filename, field):
    doc = json.loads(read(root, filename).decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(doc, dict) and set(doc) == {"version", field}
            and type(doc["version"]) is int and doc["version"] == 1,
            f"invalid {filename} schema or version")
    return doc[field]


def targets(root):
    sources = document(root, CONFIG, "sources")
    require(isinstance(sources, dict) and sources, "expected nonempty sources object")
    result = {}
    for key, spec in sources.items():
        identifier(key)
        require(isinstance(spec, dict) and set(spec) == {"path", "consumers"},
                f"invalid source: {key}")
        validate_path(spec["path"])
        consumers = spec["consumers"]
        require(isinstance(consumers, list) and consumers, f"missing consumers: {key}")
        for consumer in consumers:
            pair = key, identifier(consumer)
            require(pair not in result, f"duplicate consumer for {key}")
            result[pair] = spec["path"]
    return result


def receipts(root):
    try:
        rows = document(root, LOCK, "receipts")
    except FileNotFoundError:
        return {}
    require(isinstance(rows, list), "expected receipt list")
    result = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"source", "consumer", "path", "sha256"},
                "invalid receipt fields")
        pair = identifier(row["source"]), identifier(row["consumer"])
        validate_path(row["path"])
        require(isinstance(row["sha256"], str) and SHA.fullmatch(row["sha256"]),
                "invalid receipt digest")
        require(pair not in result, "duplicate receipt")
        result[pair] = row
    return result


def digest(root, path):
    data = read(root, path)
    if b"\0" not in data:
        # Git can check the same text out with CRLF on one machine and LF on another.
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def compare(expected, saved, current):
    """Compare exact pairs, paths and digests. Counts alone cannot establish coverage."""
    results = []
    for pair in sorted(expected.keys() | saved.keys()):
        old = saved.get(pair)
        path = expected.get(pair)
        actual = current.get(path)
        if path is None:
            state = "orphan"
        elif actual is None:
            state = "missing"
        elif old is None:
            state = "pending"
        elif path != old["path"] or actual != old["sha256"]:
            state = "stale"
        else:
            state = "current"
        results.append(dict(source=pair[0], consumer=pair[1], status=state,
                            path=path, sha256=actual, receipt=old))
    return results


def check(root, consumer=None):
    expected, saved = targets(root), receipts(root)
    if consumer is not None:
        identifier(consumer)
        expected = {k: v for k, v in expected.items() if k[1] == consumer}
        saved = {k: v for k, v in saved.items() if k[1] == consumer}
        require(expected or saved, "unknown consumer")
    current = {}
    for path in sorted(set(expected.values())):
        try:
            current[path] = digest(root, path)
        except FileNotFoundError:
            current[path] = None
    return compare(expected, saved, current)


def acknowledge(root, pair, reviewed):
    require(SHA.fullmatch(reviewed), "expected a full lowercase SHA-256 digest")
    # Exclusive creation serializes Ackpin writers. Never delete another writer's file.
    tmp = root / PENDING
    stream = tmp.open("xb")
    try:
        with stream:
            expected, saved = targets(root), receipts(root)
            require(pair in expected, "unknown source/consumer pair")
            path = expected[pair]
            require(digest(root, path) == reviewed, "source changed since review")
            row = dict(source=pair[0], consumer=pair[1], path=path, sha256=reviewed)
            if saved.get(pair) == row:
                return
            saved[pair] = row
            payload = dict(version=1, receipts=[saved[k] for k in sorted(saved)])
            data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
            require(len(data) <= MAX_BYTES, "receipt file would exceed 8 MiB")
            stream.write(data)
        require(digest(root, path) == reviewed and targets(root) == expected,
                "source or configuration changed during review")
        os.replace(tmp, root / LOCK)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"ackpin {__version__}")
    parser.add_argument("--root", type=Path, default=Path("."), help="directory with ackpin.json")
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("check", help="report acknowledgement status without writing")
    audit.add_argument("--consumer")
    audit.add_argument("--json", action="store_true")
    ack = commands.add_parser("ack", help="record one reviewed digest")
    ack.add_argument("source")
    ack.add_argument("consumer")
    ack.add_argument("--expect", required=True, metavar="SHA256")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve(strict=True)
        if args.command == "ack":
            acknowledge(root, (args.source, args.consumer), args.expect)
            print(f"recorded {args.source} -> {args.consumer} {args.expect}")
            return 0
        rows = check(root, args.consumer)
        if args.json:
            print(json.dumps(rows, sort_keys=True))
        else:
            for row in rows:
                print(f"{row['status']:8} {row['source']} -> {row['consumer']}  "
                      f"{row['sha256'] or '-'}")
        return int(any(row["status"] != "current" for row in rows))
    except (OSError, ValueError, RecursionError) as exc:
        detail = exc.strerror if isinstance(exc, OSError) else str(exc)
        print(f"ackpin: {detail}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
