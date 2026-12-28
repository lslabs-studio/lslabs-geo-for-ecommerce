# GEO for Ecommerce

[English](README.md) · **繁體中文** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

**買家問 AI 的時候，哪些問題競品的商品頁答得出來，你的卻沒寫？**

交給 AI 一個商品網址，它會逐題比較兩款商品，用自家規格改寫商品介紹和 FAQ，再列出要向供應商確認的事。

## 拿一件商品試試

用 Claude Code 或 Codex 開啟專案，準備好 **Python 3.10 以上版本**。你可以貼網址，也能直接貼兩份商品資料。

> 我們的燈低亮度最長 8 小時，高亮度最長 3 小時，電池另購。對手的燈重 450 克，隨盒附電池。幫我改好商品頁，讓 AI 能準確回答買家的問題。還缺哪些資料？

### 從規格表到買家的答案

| 買家怎麼問 | 我們的燈 | 對手的燈 |
|---|---|---|
| 盒內附電池嗎？ | 需另購 | 有附 |
| 開到最亮能用 8 小時嗎？ | 最長 3 小時 | 未說明 |
| 燈有多重？ | **向供應商確認** | 450 克 |

**商品介紹**

> 想讓照明時間更長，低亮度最長可用 8 小時。需要更亮時，切換到高亮度最長可用 3 小時。電池需另購。

**FAQ · 開到最亮也能用 8 小時嗎？**  
高亮度最長 3 小時。要使用最長 8 小時，請選低亮度。

下次找供應商時，先問這款燈的淨重。拿到數字後，就能補上買家比較時缺的那一格。

## 用五個問題跑一次比較

```sh
python -B -X utf8 skills/lslabs-geo-for-ecommerce/scripts/compare.py skills/lslabs-geo-for-ecommerce/examples/comparison.json --out trial
```

[內附範例](skills/lslabs-geo-for-ecommerce/examples/comparison.json)的五個問題，自家資料能回答 **3 題**。重量只有對手寫了，能不能淋雨則兩邊都沒提。

到 `trial/matrix.json` 查每一題的出處，將 `trial/share.md` 交給編輯。下次改版後再用原題驗收。

[比較方法](skills/lslabs-geo-for-ecommerce/comparison.md) · [批次範例](EXAMPLES.md) · [參與開發](CONTRIBUTING.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/)
