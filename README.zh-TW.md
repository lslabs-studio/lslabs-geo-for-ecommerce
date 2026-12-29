# GEO for Ecommerce

[English](README.md) · **繁體中文** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

**改商品頁前，先核對每個規格出自哪個型號。** 一款燈低亮度最長可用 8 小時，高亮度最長 3 小時。競品標了 450 克，這個重量能寫進自家的文案嗎？

離線工具會核對你選的逐字引文、分開自家與競品資料，再找出改稿裡多出的數字與單位。編輯或 Agent 負責選題、判讀引文和寫稿。程式沒有量測搜尋排名、AI 引用或推薦。

## 先跑一次範例

在下載的專案根目錄使用 Python 3.10 以上版本，只需標準函式庫。免帳號，也不用安裝 Node.js。

```sh
python skills/lslabs-geo-for-ecommerce/scripts/compare.py --example --out trial
```

[虛構的燈具範例](skills/lslabs-geo-for-ecommerce/examples/comparison.json)中，**5 題有 3 題**連到自家原文，涵蓋是否附電池、低亮度與高亮度的續航。重量只有競品寫了，兩邊都沒說能不能淋雨。

- 到 `trial/matrix.json` 檢查逐題來源。`supported` 表示原文確有這一整行，仍要讀過才知道有沒有答到問題。
- 用 `trial/source-copy.txt` 的自家摘錄寫稿，再問供應商這款燈的重量。`trial/share.md` 只列統計，不含原文。
- 在改稿 `product.md` 寫入「450 g」，把範例的 `--out trial` 換成 `--draft product.md` 再跑，結束碼 1 表示這個數字要覆核。若把兩種亮度寫反，簡式比較和型錄工具都可能漏掉。請逐句對照來源，或把亮度填入[事實帳本](EXAMPLES.md#check-a-bound-draft)。

常用時可在虛擬環境執行 `python -m pip install .`。安裝後到任意資料夾執行 `gpk-compare --example` 或 `gpk --help`。簡式比較使用英文，進階 `gpk` 命令與選用的模型改稿提示使用繁體中文。要搭配 Agent，請用原始碼裡的 [Skill 資料夾](skills/lslabs-geo-for-ecommerce/SKILL.md)。

## 怎麼選

| 手邊有什麼 | 從哪裡開始 |
|---|---|
| 兩段文案或 CSV，不用命令列 | 在本機開啟 `tools/catalog/index.html`。[選用的型錄工具](docs/zh-TW.md)以獨立的中英文規則比對常見單位與條件。 |
| 商品頁或已存的資料 | 依[比較方法](skills/lslabs-geo-for-ecommerce/comparison.md)匯入檔案。線上抓取與模型呼叫分別選用。 |
| 多份帶條件的規格稿 | 使用[事實帳本與離線檢查](WORKFLOW.zh-TW.md)。同義改寫、否定與適用範圍仍可能誤判。 |

[12 頁前測](benchmark/README.md)中，判讀模型只看單句時，方法提示與完整 Skill 的成對答對率同為 64.0%。前測未能證明完整工具寫得更好。需要反覆核對、追查引文時，再使用完整流程。

[參與開發](CONTRIBUTING.md) · [資料邊界](SECURITY.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/)
