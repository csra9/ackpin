# Ackpin

**Find out which consumers still reference an older version of a shared file.**

Your API guide changed. The docs team reviewed the new wording, but the coding agent's instructions still rely on the old contract. Both links work. Both consumers have a receipt. Only one receipt matches the file on disk.

Ackpin compares each declared **source → consumer** pair against a versioned receipt containing the source path and SHA-256 digest. Use it in pull requests for API contracts, runbooks, schema migrations and agent instructions.

**Python 3.10+ · Single file · Standard library · Offline · MIT**

## Try it in one minute

From a checkout of this repository, run the example. On Windows, `py -3` also works in place of `python`.

~~~sh
python ackpin.py --root example check
~~~

Expected output, with digests shortened here for readability:

~~~text
stale    api -> agent  30b9f511…
current  api -> docs   30b9f511…
current  format -> docs  a7c4e1a5…
~~~

Exit code **1** is intentional. The [sample contract](example/api.md) now requires a timestamp. In this fictional example, the agent receipt still points to a version that required only a request ID. The docs team has already acknowledged the change.

~~~sh
python ackpin.py --root example check --consumer docs
python ackpin.py --root example check --json
~~~

The first command exits 0. The second exits 1 and shows the stored and current digests. To finish the exercise, review the sample contract and run the following in a disposable copy. It updates just the agent receipt in `example/ackpin.lock.json`.

~~~sh
python ackpin.py --root example ack api agent --expect 30b9f511735f4eb1df9985a83da5c5c254282ed7360991ab4bec9527938df8c7
python ackpin.py --root example check
~~~

All three pairs should now be current. Edit `example/api.md` again and only its two consumers become stale. The test suite uses a fresh copy of the original example, so keep the checked-in fixture unchanged.

## Use it in a project

1. Copy [ackpin.py](ackpin.py) and retain the [license](LICENSE). There is no package installation, hosted service or API key.
2. Create `ackpin.json` in the directory you want to check. Paths are relative to this directory. Each consumer is a label for a workflow or team that needs its own review.
3. Run `python ackpin.py check`. Open the source, review how each consumer uses it and update the downstream instructions or code as needed.
4. For each reviewed pair, run `python ackpin.py ack SOURCE CONSUMER --expect DIGEST` with the full digest from the version you reviewed. A changed digest stops the write. Commit the configuration, any downstream changes and the generated `ackpin.lock.json` together.
5. In CI, run only `python ackpin.py check`. Require review of configuration and receipt changes. Automatically acknowledging files in CI would defeat the workflow.

~~~json
{
  "version": 1,
  "sources": {
    "billing": {
      "path": "docs/billing.md",
      "consumers": ["sdk", "support", "agent"]
    }
  }
}
~~~

Run from another location with `python path/to/ackpin.py --root path/to/project check`. IDs use lowercase letters, digits, underscores and hyphens, start with a letter or digit, and contain at most 64 characters. Use forward slashes in paths. Normalize line endings across operating systems before recording receipts.

## What the result means

| Status | Meaning | Next step |
|---|---|---|
| `current` | ID pair, path and file bytes match the receipt | No change detected |
| `pending` | Declared pair has no receipt | Review that consumer |
| `stale` | Path or bytes differ | Inspect the diff and review again |
| `missing` | Declared file cannot be found | Restore or correct the path |
| `orphan` | A recorded pair is no longer declared | Verify the removal, then delete only the obsolete receipt in a reviewed change |

`check` returns **0** for all current, **1** for review needed, **2** for invalid input or an operational error. `--consumer` scopes the file checks to one consumer. Unknown labels fail. `--json` writes a sorted array with current values and previous receipts to standard output. Diagnostics go to standard error.

## Boundaries

- Receipts are editable statements. They cannot establish who reviewed a change, whether anyone understood it, or whether the consumer actually adopted it. Use your repository's review controls for accountability.
- Ackpin checks the current snapshot. A file that changed and reverted to identical bytes matches again. It does not inspect Git history or infer undeclared dependencies.
- Run in a trusted, stable working directory. The reader rejects parent traversal, linked entries below the root, multiple hard links and files over 8 MiB. This is not a sandbox against concurrent filesystem manipulation. Do not run untrusted pull request code with secrets.
- A write uses a temporary file and replacement. If a crash leaves `.ackpin.tmp`, inspect it and confirm no writer is active before removing it. Never commit the temporary file.
- Receipts contain paths and digests. Keep private manifests and sensitive source references out of public repositories.

## Development

~~~sh
python -B -m unittest -v
~~~

A hard-link test requires a filesystem that supports creating hard links. See [the project's origins and evidence](ORIGINS.md) for the internal predecessor, a reproducible failure case and remaining limits. The [contribution guide](CONTRIBUTING.md) explains how to report a discrepancy safely.
