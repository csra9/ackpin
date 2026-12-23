# Why check each consumer?

The original problem was an internal handoff between projects. A source could change after a recipient acknowledged it, while the count of receipts stayed exactly the same. Counting files or checking for broken links would miss this.

## Development history

These dates describe private predecessor work and local checks. Public history starts with the first release of Ackpin. All internal projects were operated by the same person.

| Date | Evidence from the internal workflow |
|---|---|
| 2026-12-19 | A pilot tracked eight reference records and twelve receipts across three project roots. |
| 2026-12-20 | The workflow expanded to six roots. The earlier twelve receipts were retained. Path checks were revised to handle nested roots and reject overlapping directories. The expanded snapshot contained 23 references and 37 source–recipient pairs. |
| 2026-12-23 | A full historical replay stopped at a changed project instruction file. A narrower check verified that all 37 archived receipt files still matched their recorded digests. Three reference records pointed to changed content, affecting six pairs. |

Ackpin 0.1.0 extracts the per-consumer comparison into a portable Python program with a new input format. During local validation, an adapter supplied the comparison function with the historical mappings and current file digests. Its 31 current and six stale pairs matched a direct comparison of the underlying records, including the exact identities of the six affected pairs.

These are maintainer-reported checks on private material. The original system included additional project identity and routing controls. The public CLI does not implement that whole system. The internal projects are not six independent users of Ackpin. No external adoption is claimed.

## What anyone can verify

The [example](example/ackpin.json) is entirely synthetic. Its two source files have three receipts. One consumer reviewed an earlier version while another reviewed the current file. The complete receipt count is correct even when a review is stale.

Run `python -B -m unittest -v` from a clean checkout. The tests also replace a consumer while keeping the total unchanged, rename a source without changing its bytes, and change a file between inspection and acknowledgement. They check that a failed update preserves the existing receipts.

The public example tests the mechanism. Independent reproduction of the historical counts would require the private records, which are deliberately excluded.
