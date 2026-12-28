# Product evidence comparison

Treat each shop, date and variant separately. Work from the folder containing this guide. You choose the buyer questions and evaluate the meaning of each source. The script checks exact source membership. It cannot judge whether a quote really answers a question.

## From a link

```sh
python -B -X utf8 scripts/gpk.py capture "https://example.org/product" --run own
python -B -X utf8 scripts/compare.py own/snapshot.json --inspect
```

Replace the URL with the authorized public product URL. Repeat for a genuine alternative under a different folder. Use `--html FILE` or `--text FILE` with capture when the user supplied a local page. A denied, thin or incomplete page is not evidence of absence. Skip it or use a clearly identified, dated excerpt. Never bypass access controls. The inspector returns numbered-by-position text lines and the snapshot SHA-256. In your brief replace the entire own or rival object with `{"sku":"exact variant","snapshot":"own/snapshot.json","sha256":"<digest from inspect>"}`. Resolve paths relative to the brief. A file capture preserves a supplied label. It does not verify the live URL. Inspect source method and date. Never reuse an old decision with a changed source.

## From supplied text

Follow [comparison.json](examples/comparison.json). Give each source a distinct label, date of observation, model identifier and complete original lines. A shared model sold at two stores calls for a seller comparison. Price comparisons require identical variant, currency, territory, date, fees and bundle. Prefer one question per decision. Reuse the same buyer questions on both products. Include a disqualifying condition. Do not infer a rival from the model's memory. If no rival is verified use `"rival": null`. The supplied excerpt remains a human or agent assertion, not proof of capture.

## Your evidence review

- For each question, `own` and `rival` are arrays of whole lines, copied exactly. Include the matching restriction, model, footnote and units. Empty arrays mean missing evidence in the selected material. "Not included" answers the question. It does not mean missing.
- Conflicting, stale or ambiguous claims need `own_review` or `rival_review` with the reason. Never choose the more attractive value. The script withholds marked own lines even when referenced again. Verify that these declarations are accurate. A dishonest input can manufacture false evidence.
- Run `python -B -X utf8 scripts/compare.py brief.json --out check-1`. Read every linked line. Fix unsupported claims in the draft. Write your finished listing separately. Keep competitor details out of the listing. Never publish without approval. Send only the reviewed counts externally.
- Run `python -B -X utf8 scripts/compare.py brief.json --draft product.md` on your final copy. Exit 1 indicates new measurements to review against the own-only extract. Omitted measurements are informational. Matching numbers do not prove correct conditions.
- Use the same questions on the new draft. Record improvements in extractability separately from actual model behavior. To measure behavior later, preserve prompts, dates, model, locale, links and order. Check different orders and keep abstentions. A single screenshot or a rephrasing cannot isolate a ranking cause.

[Shopping in ChatGPT](https://help.openai.com/en/articles/11128490-shopping-with-chatgpt-search) · [Google product descriptions](https://support.google.com/merchants/answer/6324468?hl=en).
