# GEO for Ecommerce

**English** · [繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

**Which buyer questions can AI answer from a competitor’s product page but not yours?**

Give your agent a product URL. Get a side-by-side comparison, a rewritten listing and a buyer FAQ grounded in your specs.

## Try it on a product page

Open the project in Claude Code or Codex with **Python 3.10+**. Paste a URL or start with two product descriptions.

> Our lamp runs for up to 8 hours on low and 3 on high. The battery is sold separately. A rival's lamp weighs 450 g and comes with a battery. Rewrite our listing for AI search. What should I ask the supplier?

### From specs to answers

| What shoppers ask | Your lamp | Their lamp |
|---|---|---|
| Does it come with a battery? | Sold separately | Included |
| Will it last 8 hours on high? | Up to 3 hours | Unlisted |
| How much does it weigh? | **Ask the supplier** | 450 g |

**Product copy**

> Choose low brightness for up to 8 hours of light, or switch to high for up to 3 hours. Battery sold separately.

**FAQ · Can I get 8 hours at full brightness?**  
High lasts up to 3 hours. For up to 8 hours, use the low setting.

The comparison tells you which detail to ask for next. A supplier can fill the gap with this model’s weight.

## Run a five-question comparison

```sh
python -B -X utf8 skills/lslabs-geo-for-ecommerce/scripts/compare.py skills/lslabs-geo-for-ecommerce/examples/comparison.json --out trial
```

The [sample listing](skills/lslabs-geo-for-ecommerce/examples/comparison.json) answers **3 of 5** questions. Only the rival gives a weight. Neither page covers rain.

Open `trial/matrix.json` to see the source behind each answer. Send `trial/share.md` to your editor and run the same questions after the next update.

[How it works](skills/lslabs-geo-for-ecommerce/comparison.md) · [Catalog examples](EXAMPLES.md) · [Contribute](CONTRIBUTING.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/en/)
