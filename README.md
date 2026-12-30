# GEO for Ecommerce

**English** · [繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

**Check which claims in a product listing you can trace back to the right model.** A lamp lasts up to eight hours on low and three on high. The rival lists a weight of 450 g. Can you put “450 g” on your page?

The offline checker links your selected quotes to their source, keeps rival data separate and flags new measurements in a draft. An editor or agent chooses the questions, judges relevance and writes the copy. The checker does not measure search rankings, AI citations or recommendations.

## Run the example

From the downloaded project folder, use Python 3.10+ with its standard library. No account or Node.js is needed.

```sh
python skills/lslabs-geo-for-ecommerce/scripts/compare.py --example --out trial
```

The [fictional lamp brief](skills/lslabs-geo-for-ecommerce/examples/comparison.json) links the seller's own evidence to **3 of 5 questions**. The seller specifies battery inclusion and runtime on both settings. Only the rival lists a weight. Neither source covers rain.

- Read `trial/matrix.json` to check each link. “Supported” means a full source line matched. A true statement can still answer the wrong question.
- Use `trial/source-copy.txt` as material for a draft. Ask the supplier for the weight of this model. The summary in `trial/share.md` omits source text.
- Save a draft mentioning “450 g” and repeat the command with `--draft product.md` **in place of** `--out trial`. Exit 1 flags that measurement. Swapping the brightness labels can pass both this check and the optional catalog rules. Read each line against the source or encode the conditions in the [ledger](EXAMPLES.md#check-a-bound-draft).

For repeated use, install this checkout into a virtual environment with `python -m pip install .`. Then run `gpk-compare --example` or `gpk --help` from any folder. The comparison command uses English. The advanced `gpk` workflow uses Traditional Chinese, including its optional model rewrite prompt. To work with an agent, give it the [Skill folder](skills/lslabs-geo-for-ecommerce/SKILL.md) from this repository.

## Choose the check

| What you have | Where to start |
|---|---|
| Two texts or a CSV, no terminal | Open `tools/catalog/index.html` locally. This optional [catalog checker](EXAMPLES.md) has its own English and Chinese rules for common units and conditions. |
| A product page or saved evidence | Follow the [comparison guide](skills/lslabs-geo-for-ecommerce/comparison.md). Capture can read a saved file. Live fetches and model calls require separate choices. |
| Several drafts with conditional claims | Use the [ledger and offline checks](EXAMPLES.md#check-a-bound-draft). A match can miss paraphrases, negation and scope. |

In a [12-page pilot](benchmark/README.md), method instructions alone and the full Skill both scored 64.0% on paired questions when the reader saw one sentence. The results did not establish a writing advantage for the full tool. Use it when you need repeatable checks and an evidence trail.

[Contribute](CONTRIBUTING.md) · [Data boundaries](SECURITY.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/en/)
