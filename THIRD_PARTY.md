# 依賴與參考來源

## 執行期依賴

網頁版只用瀏覽器內建功能，CSV 命令列可用 Node.js 22 以上，完整 Skill 使用 Python 3.10 以上的標準函式庫。三者都不需安裝其他套件。

| 項目 | 用途 | 授權 | 是否必要 |
|---|---|---|---|
| [Playwright for Python](https://github.com/microsoft/playwright-python) | `gpk capture --render`，頁面需要瀏覽器渲染時使用 | Apache-2.0 | 選用，沒安裝時其他功能照常 |
| Claude Code 命令列 | `gpk baseline --reader claude --model M` 與 `gpk verify --reader claude`，可能使用額度 | 依使用者與 Anthropic 的條款 | 選用，未安裝時無法執行模型呼叫 |
| Codex 命令列 | `gpk baseline --reader codex --model M` 與 `gpk verify --reader codex --model M`，均需自選模型 | 依使用者與 OpenAI 的條款 | 選用，本版未實測 |

專案未附第三方原始碼、商品文案或模型回覆。瀏覽器與 CSV 示範參照 [Sony WF-1000XM5 使用時間表](https://helpguide.sony.net/mdr/2963/v1/en/contents/TP1000781965.html)的 AAC 音樂播放時數，例句與錯稿由本專案撰寫。其餘完整 Skill 練習使用自製的虛構商品。

建置 Python 套件使用 Hatchling，開發檢查使用 Ruff。選用的 JavaScript 開發工具及確切版本列在 [package.json](package.json) 與 [鎖檔](package-lock.json)。這些工具未打包進 Python 輪檔或獨立網頁。

## 只借概念、沒有採用程式碼的來源

| 來源 | 借用的概念 | 授權或狀態 |
|---|---|---|
| Choi 等人，[Decontextualization: Making Sentences Stand-Alone](https://arxiv.org/abs/2102.05169)（2021） | 句子離開上下文後真假條件不變，用來定義「關鍵條件」 | 論文 |
| Chen 等人，[Dense X Retrieval](https://arxiv.org/abs/2312.06648)（2023）；Gunjal 與 Durrett，[Molecular Facts](https://arxiv.org/abs/2406.20079)（2024） | 可獨立閱讀的小單位有助檢索，補回的上下文要最少 | 論文 |
| Ribeiro 等人，[CheckList](https://arxiv.org/abs/2005.04118)（2020）；Gardner 等人，[Contrast Sets](https://arxiv.org/abs/2004.02709)（2020） | 成對的最小變動題，兩題都對才得分 | 論文 |
| [TriQua](https://arxiv.org/abs/2608.05228) | 「事實加限定詞」的結構 | 論文 |
| [claim-ledger-skill](https://github.com/huazilab/claim-ledger-skill) | 主張、逐字引文、位置的台帳，以及「重複出現」「衝突」狀態 | MIT，未採用程式碼 |
| [eGEOagents](https://github.com/mverab/eGEOagents) 的 `egeo/fidelity.py` | 改稿前後數字集合的完整性檢查 | MIT，未採用程式碼 |
| [yao-geo-content-refiner](https://github.com/yaojingang/yao-geo-skills) | 事實卡的「適用邊界」欄位 | repo 標 MIT、檔頭寫保留所有權利，兩者不一致，只借概念 |
| [plain-language-rewrite](https://github.com/mohitagw15856/pm-claude-skills) | 改寫前列出事實與條件、改寫後逐項比對（提示詞版） | MIT，未採用程式碼 |
| [OpenAEO](https://github.com/wespreadjam/openaeo)、[Adobe geo-rewrite](https://github.com/adobe/skills) | Skill 的包裝方式、產物集中在單一資料夾、改稿前後對照 | MIT、Apache-2.0，未採用程式碼 |
| LS-Labs 前兩輪商品頁實驗 | 訂閱命令列的隔離呼叫方式、收據與額度安全閥、以頁為單位的配對分析 | 自有 |

BM25 與中文字元二元組切詞為自行實作。查證過的同類模組（rank_bm25、bm25s、jieba、Trafilatura、extruct）因依賴、中文切詞或會清除頁尾註腳等原因沒有採用，理由見研究紀錄。

逐字引文台帳、含適用邊界的事實卡、提示詞版的條件保留比對都已有先例。在查過的範圍內沒有找到把帳本、逐字驗證、改稿後條件綁定檢查與固定切段回放串在一起的專案，這不代表不存在。
