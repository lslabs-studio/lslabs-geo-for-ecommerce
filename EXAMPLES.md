# Product catalog checks

[Back to the project](README.md)

## Optional browser and CSV checks

### See the swap

Extract the repository ZIP. Open **`index.html`** in a modern browser. Choose **Try corrected draft** to compare the same facts with the conditions restored. In **Your copy**, paste the original specs and the new text. Review highlighted differences and recheck the edit.

No account, install, model or network is needed for the comparison. English and Traditional Chinese are built in. The example uses playback values from the [Sony WF-1000XM5 guide](https://helpguide.sony.net/mdr/2963/v1/en/contents/TP1000781965.html). We wrote the draft and its mistakes for this demo.

## Review a catalog

Open **Batch CSV** and choose [the three-product example](examples/headphones.csv). Two rows have conflicts. Change to [the corrected file](examples/corrected.csv) and recheck. Use one unique SKU per variant.

```csv
sku,reference,draft
K1,"Net weight 2 kg. Gross weight 3 kg.","Net weight 3 kg. Gross weight 2 kg."
K2,輸入功率 65 W，輸出功率 45 W。,輸入功率 65 W，輸出功率 45 W。
```

With **Node.js 22+**, the same checks work in a pipeline. The second command deliberately exits 1. The last exits 0.

```sh
node review.mjs
node review.mjs examples/headphones.csv
node review.mjs examples/corrected.csv
```

Choose `--format markdown` for a summary of counts and issue categories. Share it with a copywriter or supplier. Keep the full `--format json` report private. It includes source text, drafts and SKUs. [CSV format, supported changes and exit codes](docs/review.md).

## Choose the evidence you need

| Job | Tool | Boundary |
|---|---|---|
| Spot a rewrite that changed dimensions, power, battery conditions or weight | Browser or `review.mjs` | Deterministic patterns can miss unusual wording or flag a deliberate edit. |
| Trace a number to a specific quote on a product page | [Python Skill](skills/lslabs-geo-for-ecommerce/SKILL.md) | You or an agent prepare the claim ledger and questions. Verify the correct variant first. |
| Test whether excerpts still answer paired questions | [Reproducible fixture](benchmark/README.md) | Extractability differs from factual correctness, rankings and citations. |

The checker compares against the text you supply. It cannot authenticate the source or certify the copy. A clear result only means the supported rules did not flag an issue. It does not predict search visibility.

## Check a bound draft

This offline Python example creates a new copy of the fictional fixture in `practice` and checks a bound draft.

```sh
python -X utf8 -c "import shutil; shutil.copytree('tests/fixtures/demo', 'practice')"
python -X utf8 skills/lslabs-geo-for-ecommerce/scripts/gpk.py lint --run practice --draft bound --strict
```

The standard-library workflow accepts saved evidence. If inputs change, rerun the checks named at the top of the report. The HTML and Markdown reports withhold stale scores. The JSON keeps earlier results marked `stale` with the names of the changed files. Live capture, browser rendering and model readers are optional and have separate requirements. [Complete walkthrough in Traditional Chinese](WORKFLOW.zh-TW.md) · [Architecture](ARCHITECTURE.md) · [Known limits](docs/known-limits.md).

`node scripts/standalone.mjs review.html` builds a portable checker. [Test commands](CONTRIBUTING.md) · [Privacy](SECURITY.md) · [Changes](CHANGELOG.md) · [MIT](LICENSE) · [Sources](THIRD_PARTY.md) · [LS-Labs](https://lslabs.tw/en/)
