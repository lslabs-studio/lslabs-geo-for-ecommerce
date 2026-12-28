# GEO for Ecommerce

**給 AI 自家和競品的商品頁，拿到能直接用的介紹、FAQ 和要向供應商確認的規格。**

[英文首頁](../README.md) · [比較方法](../skills/lslabs-geo-for-ecommerce/comparison.md) · [已知限制](known-limits.md)

## 用買家的問題改寫商品頁

在能執行 Python 3.10 以上的 Codex 或 Claude Code 開啟專案，貼網址或直接給資料。

> 我們的燈低亮度最長 8 小時，高亮度最長 3 小時，電池另購。對手的燈 450 克，隨盒附電池。幫我改寫商品頁和 FAQ，順便列出要問供應商的事。

**改稿範例**  
低亮度最長可使用 8 小時，高亮度最長 3 小時。電池需另購。

**盒內有電池嗎？** 盒內不附電池。  
**高亮度也能用 8 小時嗎？** 高亮度最長 3 小時。  
**重量呢？** 目前只有對手的 450 克，請供應商確認自家型號的淨重。

## 重跑五題比較

```sh
python -B -X utf8 skills/lslabs-geo-for-ecommerce/scripts/compare.py skills/lslabs-geo-for-ecommerce/examples/comparison.json --out trial
```

內附範例中，自家資料能回答五題中的三題，只有對手交代重量，兩邊都沒說明能不能淋雨。檢查 `trial/matrix.json` 的逐題出處。可以分享 `trial/share.md` 給編輯。數字正確也可能配錯亮度，仍要逐句讀回。這份比對不能解釋搜尋排名或 AI 推薦的原因。

## 選用的規格檢查

解壓後用瀏覽器打開 `index.html`，按「繁體中文」。範例把開啟降噪時的 8 小時和關閉時的 12 小時對調了。看原稿與改稿的標示，切到修正版再重查。這是依 [Sony 說明書](https://helpguide.sony.net/mdr/2963/v1/en/contents/TP1000781965.html)數值製作的錯題。

有一整批商品時，準備 UTF-8 CSV，欄位用 `型號,原稿,改稿`。每個規格版本用不同型號。也可以用 Node.js 22 以上在專案根目錄各跑一次。

```sh
node review.mjs examples/headphones.csv --lang zh-TW
node review.mjs examples/corrected.csv --lang zh-TW
```

第一份有兩筆衝突，結束碼 1。第二份沒有觸發差異，結束碼 0。若只有需人工複核的項目則為 3，檔案格式錯誤為 2。分享摘要只列項目數和問題類型，含原稿、型號和改稿的完整報告請留在內部。

要確認數字來自原廠哪一句，請用 [Python Skill 完整流程](../WORKFLOW.zh-TW.md)。比對工具無法證明來源正確，也沒有量測搜尋排名或 AI 引用的改善。[回到首頁](../README.md)
