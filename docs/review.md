# Batch review contract

Send one listing variant at a time. Keep the units and conditions in each sentence. Compare two texts in the same language. A translation review should involve a person who can check both versions.

## Inputs and results

Use UTF-8 CSV, one header, up to 2 MB and 500 rows. Required names are `sku,reference,draft` or `型號,原稿,改稿`. Keep labels to 120 characters, each text field to 12,000. Quote commas and line breaks, and double a quote inside a quoted field. Repeat a product only with a separate variant key.

| Result | Action | CLI exit with files |
|---|---|---|
| `flag` | Compare a specific conflict with the original sheet. | 1 |
| Invalid file | Correct the input and rerun. | 2 |
| `review` | Check ambiguous, unsupported or densely packed information. | 3 if there are no flags |
| `clear` | Continue the usual product and language review. | 0 |

`node review.mjs --format template` writes an editable CSV with one intentionally incorrect example. The no-file demo exits 0. Pass a path or `-` for standard input. `--lang zh-TW` changes explanations. `--format json` carries item-level findings, while `--format markdown` emits only aggregate counts and fixed descriptions.

## A second pair to try

Start with “Input 65 W. Output 45 W.” and change it to “Input 45 W. Output 65 W.” Neither number is new. Reassigning a number changes the claim. [Try this comparison in a batch](../examples/headphones.csv).

Rules recognize common time, weight, dimension, battery, power, capacity and other unit patterns. They can associate a number with nearby mode names, audio codecs, charging case use, power direction and common limits. The exact vocabulary and interpretations are inspectable in [the checker](../tools/catalog/engine/check.js) and [its regression tests](../tests/conditions.test.mjs).

Expect gaps with unit conversions, stacked tables, complex exceptions, pronouns, multiple products in a paragraph, Chinese numerals or a source that contradicts itself. Product names containing digits may trigger manual review. An identical number can mean something new even if the surrounding prose seems familiar. For a publication decision, trace the claim back to a quote with [the ledger](../skills/lslabs-geo-for-ecommerce/references/ledger.md).

## Keep review evidence separate

The public summary omits the source, draft, filename and identifiers. The browser also offers private exports for continuing the review. Treat every imported spreadsheet as untrusted text. Import a file as text if opening it in a spreadsheet. Do not upload client sheets to public issues. [Return to the overview](../README.md)
