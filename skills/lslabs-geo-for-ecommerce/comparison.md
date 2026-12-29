# Product evidence comparison

Work from this Skill folder or replace `python scripts/compare.py` with the installed `gpk-compare` command. A human or agent picks the buyer questions and judges meaning. The program checks which full lines were selected and where they came from.

## Start with a saved page

```sh
python scripts/gpk.py capture "https://example.org/product" --html product.html --run own
python scripts/compare.py own/snapshot.json --inspect
```

Supply a saved HTML file and its actual source URL. For a text file use `--text product.txt` instead. A file capture preserves the label you give it. It cannot confirm the live URL or the date the page was originally collected. Omitting both file options fetches the URL over the network. Only fetch a public page you are authorized to access. Use a different folder for each product, date and variant. Skip a blocked or incomplete page or supply a clearly identified excerpt. Never infer a missing feature from a failed capture.

The inspector requires a `gpk.snapshot/1` file with an `ok` verdict. It pairs `lines` with `positions` in the same order. Only blocks labelled `main` or `unknown` are eligible. Check the latter carefully. Markup heuristics can misclassify sections. Read the page title, exact model, conditions and footnotes before selecting evidence.

`products` shows names, SKUs and selected fields from inline offers when the capture recognized Product or ProductGroup JSON-LD. The check includes nested `hasVariant` items and SKUs in direct `offers`. If any SKUs were extracted they must agree with one another and the brief, including case. Resolve mixed variants at the source or provide a dated excerpt. This check does not resolve linked objects, validate a feed, infer which variant was selected, or verify a price. Metadata cannot be quoted as page text.

Replace the entire `own` or `rival` object in the [example brief](examples/comparison.json) with a reference like this one.

```json
{"sku":"SKU-1","snapshot":"own/snapshot.json","sha256":"<digest from --inspect>"}
```

The path is relative to the brief or to the current directory when reading from stdin with `-`. The digest detects a changed file. Re-read changed material before reusing a decision. If two blocks share a line, use the exact inspector position to disambiguate it, for example `{"block_id":"b0007","text":"Up to 8 hours on low."}` in the question's evidence array. A unique line needs only the quoted string.

## Work from an excerpt

Use the [fictional lamp brief](examples/comparison.json) as a template. Supply a distinct source label, date, SKU and complete original lines. An excerpt records what the editor supplied. Recheck it against the original. If no rival is verified, use `"rival": null`. A shared model sold at two stores calls for a seller comparison. Compare prices only after checking variant, currency, territory, date, fees and bundle.

## Review and write

```sh
python scripts/compare.py brief.json --out check-1
python scripts/compare.py brief.json --draft product.md
```

1. Ask 2–40 distinct questions. Use the same question for both products and include a disqualifying condition. Give each question `own` and `rival` arrays of full lines. Include the model, measurements and limitations. “Battery sold separately” answers an inclusion question. An empty array means no evidence was selected.
2. Add an `own_review` or `rival_review` reason for a stale or ambiguous claim. The program marks other links to the disputed line on that side for review as well. It withholds those answers from the own-only extract. Check the annotations yourself.
3. Use a new directory. Read the linked lines in `matrix.json`. A `supported` entry confirms the link only. The program cannot tell if a real quote answers the wrong question. `source-copy.txt` contains selected own lines. Keep rival details out of your draft. Review the counts in `share.md` before sharing.
4. Write the final copy in a UTF-8 file. Exit 1 flags a recognized measurement missing from the extract. Omissions are informational. Preserve unit case, especially for `mW` and `MW` or `Mb/s` and `MB/s`. The parser treats one or two digits after a single comma as a decimal fraction and groups of three as thousands. Confirm regional formatting before comparison. Exit 2 indicates invalid input such as an empty draft or an unusable snapshot. Exit 0 still leaves negation, paraphrases and swapped conditions to check. Use the [ledger](SKILL.md) for more detailed checks.
5. Re-read the draft against the original questions. Keep editorial coverage separate from observed search behavior. These checks cannot identify a cause of ranking or recommendation changes.
