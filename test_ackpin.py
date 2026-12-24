"""Run with python -B -m unittest -v from the repository root."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ackpin as ap


class AckpinTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "example"
        shutil.copytree(Path(__file__).parent / "example", self.root)
        self.config = self.root / ap.CONFIG
        self.lock = self.root / ap.LOCK
        self.api = self.root / "api.md"
        self.sha = hashlib.sha256(self.api.read_bytes()).hexdigest()

    def run_cli(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = ap.main(["--root", str(self.root), *args])
        self.assertEqual(code, status, err.getvalue())
        return out.getvalue()

    def ack(self, code=0):
        self.run_cli("ack", "api", "agent", "--expect", self.sha, code=code)

    def edit(self, path, action):
        doc = json.loads(path.read_bytes())
        action(doc)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def test_standalone_from_another_directory(self):
        script = self.root.parent / "ackpin.py"
        shutil.copyfile(ap.__file__, script)
        result = subprocess.run([sys.executable, "-I", "-B", str(script), "check", "--json"],
                                cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(1, result.returncode)
        self.assertEqual(["stale", "current", "current"],
                         [r["status"] for r in json.loads(result.stdout)])

    def test_one_receipt_changes(self):
        old = ap.receipts(self.root)
        self.ack()
        self.run_cli("check")
        new = ap.receipts(self.root)
        self.assertEqual([("api", "agent")], [k for k in old if old[k] != new[k]])
        once = self.lock.read_bytes()
        self.ack()
        self.assertEqual(once, self.lock.read_bytes())

    def test_no_lock_is_pending_and_read_only(self):
        self.lock.unlink()
        self.assertEqual(3, self.run_cli("check", code=1).count("pending"))
        self.assertFalse(self.lock.exists())
        self.ack()
        self.assertEqual(2, self.run_cli("check", code=1).count("pending"))

    def test_wrong_pair(self):
        old = self.lock.read_bytes()
        self.run_cli("ack", "format", "agent", "--expect", self.sha, code=2)
        self.assertEqual(old, self.lock.read_bytes())

    def test_changed_after_review(self):
        old = self.lock.read_bytes()
        self.api.write_bytes(b"new revision")
        self.ack(2)
        self.assertEqual(old, self.lock.read_bytes())

    def test_edit_during_write(self):
        old = self.lock.read_bytes()
        with patch.object(ap, "digest", side_effect=[self.sha, "0" * 64]):
            self.ack(2)
        self.assertEqual(old, self.lock.read_bytes())
        self.assertFalse((self.root / ap.PENDING).exists())

    def test_another_writer(self):
        pending = self.root / ap.PENDING
        pending.write_bytes(b"in use")
        self.ack(2)
        self.assertEqual(b"in use", pending.read_bytes())

    def test_duplicate_keys(self):
        self.config.write_bytes(b'{"version":1,"version":1,"sources":{}}')
        self.run_cli("check", code=2)

    def test_duplicate_receipts(self):
        self.edit(self.lock, lambda x: x["receipts"].append(x["receipts"][0]))
        self.run_cli("check", code=2)
        self.ack(2)

    def test_malformed_lock_is_not_replaced(self):
        self.lock.write_bytes(b"not JSON")
        self.ack(2)
        self.assertEqual(b"not JSON", self.lock.read_bytes())

    def test_wrong_version(self):
        self.edit(self.config, lambda x: x.update(version=True))
        self.run_cli("check", code=2)

    def test_renamed_path_same_bytes(self):
        self.ack()
        self.api.rename(self.root / "renamed.md")
        self.edit(self.config, lambda x: x["sources"]["api"].update(path="renamed.md"))
        self.assertEqual(2, self.run_cli("check", code=1).count("stale"))

    def test_consumer_replaced_same_count(self):
        self.edit(self.config, lambda x: x["sources"]["api"].update(consumers=["docs", "sdk"]))
        report = self.run_cli("check", code=1)
        self.assertIn("orphan", report)
        self.assertIn("pending", report)

    def test_isolated_consumer_and_missing_file(self):
        self.ack()
        (self.root / "format.md").unlink()
        self.assertIn("missing", self.run_cli("check", code=1))
        self.run_cli("check", "--consumer", "agent")
        self.run_cli("check", "--consumer", "typo", code=2)

    def test_duplicate_consumers(self):
        self.edit(self.config, lambda x: x["sources"]["api"].update(consumers=["docs", "docs"]))
        self.run_cli("check", code=2)

    def test_reject_unsafe_paths(self):
        for name in ("../foo", "/etc/foo", "C:/foo", "a\\b", "x//y", "a/./b",
                     ".git/config", "CON.txt", ap.LOCK, ap.CONFIG):
            with self.subTest(name=name):
                self.edit(self.config, lambda x: x["sources"]["api"].update(path=name))
                self.run_cli("check", code=2)

    def test_hard_link(self):
        (self.root / "alias").hardlink_to(self.api)
        self.run_cli("check", code=2)

    def test_file_size_limit(self):
        with self.api.open("wb") as stream:
            stream.truncate(ap.MAX_BYTES + 1)
        self.run_cli("check", code=2)

    def test_utf8_path_and_source(self):
        path = self.root / "guía.md"
        self.api.rename(path)
        path.write_bytes("Nueva guía\n".encode())
        self.edit(self.config, lambda x: x["sources"]["api"].update(path=path.name))
        self.sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.ack()
        self.run_cli("check", "--consumer", "agent")

    def test_line_endings_do_not_make_text_stale(self):
        self.ack()
        lf = self.api.read_bytes()
        self.assertNotIn(b"\r", lf)
        self.api.write_bytes(lf.replace(b"\n", b"\r\n"))
        self.run_cli("check")
        self.ack()
        self.api.write_bytes(lf.replace(b"\n", b"\r\n") + b"new rule\r\n")
        self.run_cli("check", code=1)

    def test_binary_line_endings_still_count(self):
        self.api.write_bytes(b"\0a\n")
        unix = ap.digest(self.root, "api.md")
        self.api.write_bytes(b"\0a\r\n")
        self.assertNotEqual(unix, ap.digest(self.root, "api.md"))

    def test_agent_instruction_example(self):
        self.root = self.root.parent / "agents"
        shutil.copytree(Path(__file__).parent / "example-agents", self.root)
        rows = json.loads(self.run_cli("check", "--json", code=1))
        self.assertEqual({"claude-md": "current", "agents-md": "stale", "error-skill": "stale"},
                         {row["consumer"]: row["status"] for row in rows})
        (self.root / "shared/errors.md").write_bytes(b"changed again\n")
        rows = json.loads(self.run_cli("check", "--json", code=1))
        self.assertEqual({"stale"}, {row["status"] for row in rows})


if __name__ == "__main__":
    unittest.main()
