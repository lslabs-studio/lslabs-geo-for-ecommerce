# GEO for Ecommerce changes

## 0.5.0rc1 · Unreleased

- Install `gpk` and `gpk-compare` from a local checkout. Try `gpk-compare --example` outside the source tree.
- Trace snapshot quotes to eligible block IDs and check declared SKUs. Reinspect ambiguous sources. An empty draft or out-of-scope ledger citation now fails.
- Choose both a reader and model explicitly for `baseline`. Reject mismatched reader receipts and truncated numbers in quotes. Estimate verification calls with `verify --reader claude --limit 0` without installing a model client.
- The optional browser viewer moved to `tools/catalog/index.html`. The CSV and standalone build commands are unchanged.

## 0.4.1

Renamed Product Copy Check to GEO for Ecommerce. Use `lslabs-geo-for-ecommerce` for new installations. The four README editions share a runnable example.

## 0.4.0

Renamed GEO Page Kit to Product Copy Check. Use `product-copy-check` for new installations. Keep the old folder outside your skills directory if you need to roll back. Existing results remain readable.

## 0.3.0

Compare buyer questions with separate, dated product evidence. Deliver own-only copy, an evidence matrix and follow-up gaps in chat.

## 0.2.0 · Release candidate

Add a local English and Traditional Chinese review tool, per-SKU CSV checks and a Markdown summary. Link numbers to modes, directional power, measurements and qualifiers. Dense and ambiguous cases can be held for review.

Preserve the detailed Skill and ledger workflow. Improve receipt handling for long Windows paths. Recheck evidence after edits to probes, mappings and snapshots. Flag negated settings and swapped everyday labels. Preserve adjacent files when saving captures.

[Quick start](README.md) · [How to report a case](CONTRIBUTING.md)
