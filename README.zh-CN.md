# GEO for Ecommerce

[English](README.md) · [繁體中文](README.zh-TW.md) · **简体中文** · [日本語](README.ja.md)

**改商品详情页前，先核对每项参数对应的型号。** 一款灯低亮度下最长用 8 小时，高亮度下最长用 3 小时。竞品标了 450 克，这个重量能写进自家文案吗？

离线工具逐行核对你选的引文，分开自家和竞品资料，再找出新文案里多出的数值和单位。编辑或智能体负责选题、判断引文是否相关、撰写文案。程序没有测量搜索排名、AI 引用或推荐。

## 先跑一次示例

在下载的项目根目录使用 Python 3.10 或更高版本，只需标准库。无需账号，也不用安装 Node.js。

```sh
python skills/lslabs-geo-for-ecommerce/scripts/compare.py --example --out trial
```

[虚构的灯具示例](skills/lslabs-geo-for-ecommerce/examples/comparison.json)中，**5 个问题有 3 个**关联了自家原文，涉及是否附电池、低亮度和高亮度的续航时间。重量只有竞品写了，两边都没说能不能淋雨。

- 在 `trial/matrix.json` 核对每条来源。`supported` 表示原文确有这一整行，能否回答问题仍需判断。
- 用 `trial/source-copy.txt` 中的自家摘录写稿，再问供应商这款灯的重量。`trial/share.md` 只列统计，不含原文。
- 在新文案 `product.md` 写入“450 g”，把示例里的 `--out trial` 换成 `--draft product.md` 重跑，退出码 1 表示这个数值需要核实。若把两种亮度写反，简式比较和批量工具都可能漏掉。请逐句核对来源，或把亮度写入[事实台账](EXAMPLES.md#check-a-bound-draft)。

需要经常使用时，在虚拟环境执行 `python -m pip install .`。安装后在任意目录执行 `gpk-compare --example` 或 `gpk --help`。简式比较使用英文，进阶 `gpk` 命令和可选的模型改写提示使用繁体中文。与智能体配合时，请使用源码中的 [Skill 目录](skills/lslabs-geo-for-ecommerce/SKILL.md)。

## 怎么选

| 手边有什么 | 从哪里开始 |
|---|---|
| 两段文案或 CSV，不用命令行 | 在本地打开 `tools/catalog/index.html`。[可选的商品批量检查工具](EXAMPLES.md)用独立的中英文规则核对常见单位和条件。 |
| 商品页或已保存的资料 | 依照[比较方法](skills/lslabs-geo-for-ecommerce/comparison.md)导入文件。在线抓取和模型调用分别启用。 |
| 多份带条件的参数文案 | 使用[事实账本和离线检查](EXAMPLES.md#check-a-bound-draft)。同义改写、否定和适用范围仍可能误判。 |

[12 个页面的初步实验](benchmark/README.md)中，模型只读单句时，方法提示和完整 Skill 的配对答对率同为 64.0%。实验没有证实完整工具在写作上的优势。需要反复核对、追查引文时，再使用完整流程。

[参与开发](CONTRIBUTING.md) · [数据边界](SECURITY.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/)
