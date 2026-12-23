# Contributing to Ackpin

Start with a failing example that uses invented data. Include the Python version, operating system, exact command, expected exit code and observed status for each affected pair. Do not attach a company's real policies, private paths, lock files or agent logs.

For a change, add a regression test and a case that should remain current. Run `python -B -m unittest -v` on a clean checkout. Keep the CLI usable as one file with Python's standard library. Explain any change to the manifest, receipt schema or exit codes so existing consumers can migrate safely.

The repository owner is responsible for triage, review, release decisions and compatibility. AI-assisted changes are welcome with a reproducible test and an explanation of their limits. If a report contains sensitive details, use a private reporting channel if one is available. Do not post those details in a public issue.
