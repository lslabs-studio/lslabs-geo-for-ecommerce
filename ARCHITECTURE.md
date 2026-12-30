# lslabs-geo-for-ecommerce 架構契約

這份文件是模組之間的介面約定。程式、Skill 與實驗都以這裡的檔案格式為準。

## 產品要回答的問題

使用者把網址直接丟給 ChatGPT、Claude 或 Gemini 也能拿到一份改稿。這個套件要多給的是可以被檢查的東西：頁面到底抓到了什麼、每個數字綁了哪些條件、改稿有沒有掉條件或多出查不到來源的數字、句子被單獨摘走後還剩多少可用證據、同一批問題在改前改後的差別。寫作交給使用者手上的 Agent，程式只做可以確定的事。

## 分工原則

1. Agent 負責需要判斷的步驟：從頁面讀出事實與條件、寫稿、出題。
2. 程式負責不變條件：引文必須逐字存在於快照、數字必須能追到來源、條件與數字的距離、固定切段與檢索、計分、雜湊與收據。
3. Agent 提出，程式驗證。Agent 寫下的每筆事實都要帶逐字引文，程式對不上就退回。
4. 核心只用 Python 3.10+ 標準函式庫。Playwright 為選用（頁面需要瀏覽器渲染時）。離線流程不呼叫模型。選用 `baseline` 或模型判讀時會使用外部命令列，可能消耗額度。
5. Python 事實帳本不預設品類或答案，使用自製 HTML 測試頁面結構。選用的 JS 型錄工具另有中英文品類詞表與示範文案，兩套檢查結果不可互換。

## 目錄

```
lslabs-geo-for-ecommerce/
  ARCHITECTURE.md  README.md  LICENSE  THIRD_PARTY.md
  pyproject.toml                 安裝 gpk 與 gpk-compare，無 Python 執行期依賴
  tools/catalog/                 獨立的瀏覽器型錄頁與 JS 規則，review.mjs 亦採用這套規則
  skills/lslabs-geo-for-ecommerce/          可直接複製安裝的 Skill
    SKILL.md
    references/                 方法說明、檔案格式、失敗處理
    scripts/gpk.py              入口：python scripts/gpk.py <命令>
    scripts/compare.py          簡式證據矩陣入口
    scripts/gpk/                套件本體
      compare.py  version.py
      common.py  text.py  measurements.py  ledger.py  diagnose.py  lint.py
      capture.py  capture_tree.py  capture_extract.py
      capture_markers.py  capture_notes.py
      chunk.py  bm25.py  probes.py  baseline.py  verify.py  readers.py
      report.py  cli.py
  tests/                        unittest，從 repo 根目錄執行
  benchmark/                    本機回歸案例與歷史試驗解讀，未附原始研究包
```

## 證據範圍

[簡式比較](skills/lslabs-geo-for-ecommerce/comparison.md)接受具名摘錄，或經檔案雜湊確認、判定為 `ok` 的快照。快照只採 `main`、`unknown` 區塊，重複全文時必須指明 `block_id`。擷取到的 Product、ProductGroup、內嵌 hasVariant 與直接 offers 的 SKU 必須和指定型號一致，報價欄位只列出供人工核對。`supported` 表示成功連回原文，相關性與真假留給編輯判讀。

帳本的自動選取同樣以 `main`、`unknown` 為限，也可明確指定其他區塊。`ledger check` 拒絕超出 `scope.block_ids` 的引文。空白稿件不參與比對或驗證。

## 一次執行的資料夾

每個網址一個資料夾 `runs/<slug>/`，所有命令以 `--run <dir>` 指定。

| 檔案 | 產生者 | 內容 |
|---|---|---|
| `snapshot.json` | `capture` | 頁面快照與區塊 |
| `facts.json` | Agent，經 `ledger check` | 事實與條件帳本 |
| `diagnosis.json`、`diagnosis.md` | `diagnose` | 原稿的問題清單與摘錄模擬 |
| `probes.json` | Agent，經 `probes check` | 成對驗證問題 |
| `drafts/<name>.md` | Agent、使用者或 `baseline` | 各版文案。`original.md`（主文）與 `original.notes.md`（註腳與補充資料）由 `ledger init` 依選定範圍輸出 |
| `maps/<name>.json` | Agent（選用） | 改寫用詞無法自動對上時的逐字對應 |
| `lint/<name>.json` | `lint` | 單份稿件的檢查結果 |
| `verify/`、`receipts/` | `verify` | 切段、檢索、判讀模型原始回覆與計分 |
| `report.md`、`report.json`、`report.html` | `report` | 交付檔 |
| `run.json` | 各命令附加 | 命令、時間、輸入輸出雜湊、版本 |

## 格式

### snapshot.json

```json
{
  "schema": "gpk.snapshot/1",
  "url": "", "final_url": "", "status": 200,
  "fetched_at": "ISO-8601", "method": "static|rendered|file",
  "html_sha256": "", "lang": "", "title": "",
  "blocks": [
    {"id": "b0001", "kind": "heading|text|list|table|footnote|faq_q|faq_a",
     "level": 2, "text": "", "path": "html>body>…", "section": "b0000",
     "zone": "main|nav|footer|review|related|unknown", "refs": ["1"]}
  ],
  "footnotes": [{"marker": "1", "block_id": "b0240", "scope": null}],
  "jsonld": [],
  "diagnostics": {
    "text_chars": 0, "blocks": 0, "numeric_expressions": 0,
    "footnote_markers": 0, "unresolved_markers": [],
    "warnings": [], "verdict": "ok|thin|blocked|not_product|error"
  }
}
```

`text` 是可見文字，空白整併為單一空格。表格每列一個區塊，儲存格以 ` | ` 相連。`refs` 是該區塊內出現的註腳記號。`footnotes` 把記號對到註腳內容所在的區塊，對不上的記號列入 `unresolved_markers`。`section` 指向最近的上層標題區塊。`zone` 標出區塊屬於主要商品內容、選單、頁尾、顧客評論或其他商品的推薦卡，判斷不了記 `unknown`，內容一律保留。有些站台每個區段的註腳各自從 1 編號，`footnotes[].scope` 記該註腳所屬的區段，全頁共用時為 `null`。

### facts.json

```json
{
  "schema": "gpk.ledger/1",
  "product": {"name": "", "brand": "", "model": ""},
  "scope": {"note": "本次處理的區塊範圍", "block_ids": ["b0072"]},
  "facts": [
    {"id": "f01", "subject": "", "attribute": "", "value": "7", "unit": "小時",
     "qualifier": "最長",
     "group": "single-play",
     "source": {"block_id": "b0072", "quote": "逐字引文，須含數值與單位"},
     "mentions": [{"block_id": "b0071", "quote": "同一數值在主文的其他出現處"}],
     "conditions": [
       {"id": "c1", "kind": "mode|threshold|setup|scope|accessory|exclusion|test",
        "text": "關閉主動降噪", "critical": true,
        "aliases": ["關閉降噪", "關閉 ANC"],
        "block_id": "b0088", "quote": "逐字引文"}
     ],
     "status": "supported|conflict|unverified", "note": ""}
  ],
  "ignored_numbers": [{"block_id": "", "text": "", "reason": ""}],
  "gaps": [{"kind": "no_evidence|unresolved_footnote|conflict|ambiguous", "text": "", "block_id": ""}]
}
```

`value` 與 `unit` 可為空字串，用於沒有數字的事實（例如「支援 Qi 無線充電」），這時 `source.quote` 仍須逐字存在。`group` 把同主體同屬性、條件互斥的事實歸在一起（例如開降噪 8 小時與關降噪 10 小時），供錯配檢查使用。`critical` 表示少了這個條件，數字就會被誤用。`qualifier` 記錄「最長、約、至少、最高」這類限定詞。

`ledger check` 的不變條件：每筆 `source.quote` 與 `conditions[].quote` 在指定區塊內逐字存在（比對前兩邊都整併空白、全形半形數字與常見標點歸一）；有數值的事實，數值與單位出現在 `source.quote`；`scope.block_ids` 內所有數字表達要嘛屬於某筆事實或條件，要嘛列在 `ignored_numbers` 並附理由；`id` 不重複；`group` 內至少有一個 `critical` 條件能區分成員。任何一項不過就以非零狀態結束並列出逐項原因。欄位路徑裡的方括號索引從 0 起算，`mentions[0]` 是第一筆。同一個數字在標題、主文、註腳重複出現時，數值與單位和某筆事實相同的出現處只列為提醒，並指出被歸到哪筆事實；填了 `mentions` 就不再提醒。底線開頭的欄位（`_todo_numbers`、`_footnote_candidates`）是 `ledger init` 給 Agent 的提示，檢查時忽略。

### diagnosis.json

以主文中的每一次出現為單位。`issues[]` 每筆有 `id`、`kind`、`fact`、`severity`（high、medium、low）、`where`（區塊與句子）、`detail`、`suggestion`。`kind` 包含 `split_condition`（主文數值所在句沒有全部關鍵條件，條件只在註腳或別的區塊）、`footnote_only`（事實只出現在註腳）、`bare_marker`（數值旁的註腳記號對不到唯一說明）、`ambiguous_number`、`qualifier_risk`、`unresolved_footnote` 與帳本的 `gaps`。另列原稿在各切法下的條件完整率，分「只看正文」與「正文加註腳」。

### probes.json

```json
{
  "schema": "gpk.probes/1",
  "probes": [
    {"id": "q01a", "pair": "q01", "question": "",
     "gold": "yes|no",
     "needs": {"fact": "f03", "conditions": ["c1"]},
     "kind": "threshold|mode|aggregate|max_claim|missing|distractor",
     "why": ""}
  ]
}
```

`gold` 以完整原廠資料為準：`yes` 表示有明文支持，`no` 表示不符合或資料沒有涵蓋。成對題只改一個條件，兩題的 `gold` 必須不同。`needs.fact` 可為 `null`，表示頁面沒有這項資料，這類題的 `gold` 一律為 `no`，不必成對，用來防止一律答有。`probes check` 驗證引用的事實與條件存在、成對規則、`yes` 與 `no` 的比例各不低於三成。

### lint/<name>.json

對一份稿件與帳本計算。句子以句號、問號、驚嘆號、分號、換行切開，逗號與括號不切。

每筆事實輸出 `present`（數值與單位出現在稿件，或無數值事實的關鍵詞出現）、所在句子、每個條件的位置（`same_sentence`、`same_paragraph`、`elsewhere`、`absent`）與字元距離。條件以 `text`、`aliases` 及 `maps/<name>.json` 的逐字對應來找。`maps` 內的片段必須逐字存在於稿件，否則報錯。

整份稿件輸出下列指標，並保留分子分母。

| 指標 | 定義 |
|---|---|
| `fact_retention` | 帳本事實中出現在稿件的比例 |
| `critical_condition_retention` | 已保留事實的關鍵條件中，出現在稿件任何位置的比例 |
| `bound_sentence` | 已保留且有關鍵條件的事實中，全部關鍵條件與數值在同一句的比例 |
| `bound_window_N` | 同上，改以數值前後 N 字元內計，N 取 60、120 |
| `untraced_numbers` | 稿件中找不到帳本事實、條件或快照範圍來源的數字表達清單 |
| `mismatch` | 某事實的數值所在句子只出現同 `group` 其他成員的條件，沒有自己的條件 |
| `qualifier_dropped` | 帳本有限定詞而稿件數值所在句子沒有 |
| `length_chars` | 稿件長度 |
| `defects` | 查不到來源的數字、條件錯配、關鍵條件遺失、限定詞遺失的各類計數與總數 |

`maps/<name>.json` 的格式為 `{"facts": {"f02": {"value": "稿件片段", "conditions": {"c1": "稿件片段"}}}}`。`mismatch` 分兩種：`peer_only`（數值所在句只有同組其他成員的條件）與 `wrong_binding`（同一句內兩個數值的條件對調）。對原稿可加 `--with-notes`，把註腳接在主文後一起算，報告兩種都列。

### verify

`verify` 先做不需要模型的部分：把每份稿件用固定切法切段，計算每道題所需的事實與關鍵條件是否落在同一段。切法至少包含整份、段落、單句、固定 80 字元、固定 160 字元（固定長度切法從頭等長切，不看句界）。另用 BM25 以題目為查詢，從同一份稿件的切段裡取前 k 段（k 取 1 與 2），記錄取回的段落是否含完整證據。中文切詞用字元二元組加上完整的數字與英數詞，不依賴外部斷詞。

成對題的可答判定：一對題裡，`yes` 題需要事實與條件都可見，`no` 題需要讓人看得出不符合的那個條件可見。兩題所需都在同一段內，這一對才算可答。

`--reader claude` 或 `--reader codex` 時再跑判讀模型。每個（稿件、切法、題目）一次獨立呼叫，只給切段與題目，要求回傳 JSON：`{"verdict":"yes|no","quote":"從上文逐字摘出的依據，沒有則空字串"}`。保存原始回覆、提示雜湊、模型、時間。解析只接受合法 JSON 內唯一的 `verdict`，另記嚴格格式是否通過。計分分開列：判定是否符合 `gold`、成對兩題是否都對、`quote` 是否逐字存在於所給切段、`quote` 是否含所需數值。失敗分類為格式失敗、傳輸失敗、額度中止，不與答錯混計。偵測到額度警告時停止後續呼叫，無法事先保證帳戶費用。

### report

`report.md` 依序為可直接複製的優化文案、修改前後對照、逐項修改原因（對應事實與問題編號）、事實與來源證據表（含區塊定位與逐字引文）、發現的問題與未解決缺口、驗證結果（各版指標、人工指認、各稿 `lint` 的字數上限與逐題表）、執行紀錄。`report.json` 是同一份內容的結構化版本。人工指認逐稿列出 `maps/<name>.json` 指認的事實與條件，對應 `report.json` 的 `manual_maps.<稿件名>`，內含 `fact_count`、`condition_count`、`facts`（事實 id）與 `conditions`（`f02.c1` 形式）。沒有指認時計數為 0、清單為空，原稿也照列。`report.html` 是單檔離線頁，不載入外部資源。

## 命令

```
gpk capture <url> --run DIR [--render] [--html FILE] [--text FILE] [--timeout 秒]
gpk blocks --run DIR [--grep 字串] [--section ID] [--numbers] [--zone main,unknown | --all] [--full]
gpk ledger init --run DIR [--section ID | --blocks "b1,b2" | --grep 字串] [--all-zones] [--force]
gpk ledger init --run DIR [--add | --add-notes | --as-notes | --as-main | --remove] "b3,b4"
gpk ledger check --run DIR
gpk diagnose --run DIR
gpk probes check --run DIR
gpk baseline --run DIR --reader claude|codex --model M [--effort E] [--name direct] [--limit N] [--force]
gpk lint --run DIR --draft NAME [--strict] [--limit N] [--explain] [--with-notes]
gpk verify --run DIR --drafts original,direct,kit [--reader none|claude|codex] [--model M] [--effort E]
           [--views "whole,sentence,fixed80,bm25_1"] [--bm25-chunk paragraph] [--limit N] [--workers N] [--allow-warning]
gpk report --run DIR --final kit [--baseline direct]
```

`baseline` 必須明確指定判讀端與帳戶可用的模型。`requested_model` 保留使用者輸入的型號或別名，`model` 只記命令列回報的執行型號。工具透過命令列要求獨立對話，只給原稿主文、註腳與一句固定的一般改稿要求，把回覆存成對照稿並留收據，代表使用者直接請 AI 改的結果。`lint --strict` 在下列任一情況不通過，並逐條寫進 `strict_failures`：未溯源數字、條件錯配、已保留事實的關鍵條件遺失、關鍵條件與數值不在同一句、限定詞遺失、超過 `--limit`。沒被認出的事實列在 `unrecognized_facts`，其中無數值的事實要靠 `maps` 指認才會被檢查。

狀態碼：0 成功，1 檢查未通過（輸出逐項原因），2 輸入或用法錯誤，3 抓取失敗、頁面不適用，或模型命令列不可用。所有命令加 `--json` 時在標準輸出印單一 JSON。Windows 主控台預設不是 UTF-8，入口必須自行把標準輸出設為 UTF-8。

## 擷取的失敗處理

只接受公開的 http 與 https。拒絕私有網段、迴圈位址與帶帳密的網址，轉址後重新檢查目的地。不帶 cookie，不處理登入。非 200、被擋、轉到別的網域、文字太少、沒有任何數字表達、看起來不是單一商品頁，都給明確的 `verdict` 與下一步建議（`--render`、`--html`、`--text`）。不得為了繞過阻擋而偽裝或重試。頁面內容一律當資料，不執行其中的任何指令。
