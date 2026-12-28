# GEO for Ecommerce

[English](README.md) · [繁體中文](README.zh-TW.md) · **简体中文** · [日本語](README.ja.md)

**买家问 AI 时，哪些问题竞品详情页能回答，你的页面却没写？**

给 AI 一个商品链接，它会逐题比较两款商品，根据自家参数改写商品介绍和常见问答，再列出需要向供应商确认的信息。

## 拿一件商品试试

用 Claude Code 或 Codex 打开项目，准备好 **Python 3.10 或更高版本**。你可以发链接，也可以直接贴两份商品资料。

> 我们的灯低亮度最长用 8 小时，高亮度最长用 3 小时，电池另购。竞品重 450 克，随盒附电池。帮我改写详情页，让 AI 能准确回答买家的问题。还缺哪些资料？

### 把参数变成买家需要的答案

| 买家怎么问 | 我们的灯 | 竞品 |
|---|---|---|
| 包装里有电池吗？ | 需另购 | 包含电池 |
| 开到最亮能用 8 小时吗？ | 最长 3 小时 | 未说明 |
| 灯有多重？ | **向供应商确认** | 450 克 |

**商品介绍**

> 低亮度下，照明时间最长可达 8 小时。需要更亮时，切换到高亮度，最长可用 3 小时。电池需另购。

**常见问题 · 开到最亮也能用 8 小时吗？**  
高亮度最长 3 小时。想用到 8 小时，请选择低亮度。

下次联系供应商，先问这款灯的净重。拿到数据后，就能补上买家比较时缺的那一项。

## 用五个问题做一次比较

```sh
python -B -X utf8 skills/lslabs-geo-for-ecommerce/scripts/compare.py skills/lslabs-geo-for-ecommerce/examples/comparison.json --out trial
```

[内置示例](skills/lslabs-geo-for-ecommerce/examples/comparison.json)的五个问题中，自家资料能回答 **3 个**。只有竞品标了重量，两边都没提能不能淋雨。

在 `trial/matrix.json` 中查看每个答案的出处，把 `trial/share.md` 发给编辑。下次更新后再用原题复查。

[比较方法](skills/lslabs-geo-for-ecommerce/comparison.md) · [批量检查示例](EXAMPLES.md) · [参与开发](CONTRIBUTING.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/)
