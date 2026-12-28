# 評測怎麼做

這份文件說明兩項實驗的設計與執行步驟，以及如何只用本專案內的合成資料重現核心判定。實驗結果的摘要在[完整流程](../WORKFLOW.zh-TW.md#方法與研究依據)。

## 先用合成資料重現程式判定

這一節不呼叫模型，也不連網。它示範同一筆資訊寫成四種樣子時，程式怎麼判。

### 直接跑測試

在專案根目錄執行：

```
python -X utf8 -m unittest tests.test_verify.Retrieval.test_four_versions -v
```

這個測試在 `tests/test_verify.py`，四個版本的文字寫在檔案開頭的 `BOUND`、`SPLIT`、`MISSING`、`PLACEBO`，帳本與題目取自 `tests/fixtures/demo/` 的虛構耳機。它確認的事情如下，數字是成對可答的比例。

| 版本 | 內容 | 整份 | 單句 |
|---|---|---|---|
| `BOUND` | 條件貼著數字 | 測試未指定 | 100% |
| `PLACEBO` | 只改用詞，條件仍在同一句 | 測試未指定 | 100% |
| `SPLIT` | 條件移到文末 | 100% | 0% |
| `MISSING` | 條件刪除 | 0% | 0% |

`MISSING` 在所有切法都是 0%。

相關的測試還有兩組。`tests/test_lint.py` 的 `Positions` 檢查條件位置的判定（同句、同段、別段、沒有寫），`Mismatch` 檢查條件寫錯，也就是把甲條件的數字配到乙條件。

```
python -X utf8 -m unittest tests.test_lint -v
```

### 用命令列自己試

想看完整輸出，可以複製一份測試資料，再放進自己寫的稿件。不要直接在 `tests/fixtures` 裡執行，命令會寫入結果檔。先照[完整流程](../WORKFLOW.zh-TW.md#只用命令列)定義 `gpk`，再複製資料夾。

Windows PowerShell：

```powershell
New-Item -ItemType Directory -Force runs | Out-Null
Copy-Item -Recurse tests/fixtures/demo runs/demo
```

macOS／Linux：

```bash
mkdir -p runs
cp -R tests/fixtures/demo runs/demo
```

在 `runs/demo/drafts/` 新增 `missing.md`，內容如下：

```
單次播放最長 8 小時，也可達 10 小時。
充電 10 分鐘可聽 2 小時。
```

再和資料夾裡原有的 `bound.md` 一起檢查：

```
gpk lint --run runs/demo --draft missing --strict
gpk verify --run runs/demo --drafts "bound,missing"
```

`lint` 會以狀態碼 1 結束，列出開啟降噪、關閉降噪、20W 充電器三個關鍵條件沒有寫進稿件。`verify` 在單句切法的成對可答，`bound` 是 2/2，`missing` 是 0/2。

`bound` 在固定 80 字元切法只有 1/2，因為切點剛好落在句子中間。這也說明固定長度切法的結果會受位置影響。

## 研究包為什麼沒有放進來

兩項實驗的完整材料在另一個研究資料夾，名稱是 `research/geo-page-method-2026-12-26/`。裡面有第三方商品頁的文字、依這些頁面改寫的稿件，以及模型的原始回覆，我們沒有權利再散布，所以沒有收進本專案。

下面列出命令，是為了讓人看懂流程、檢查設計，或在自己的環境照著重建。這些腳本以相對位置引用本套件，校準實驗的舊量尺還會引用前一輪研究的程式，單獨複製出來不能直接執行。

## 共同的研究紀律

**先凍結，再執行。** 規約在取得任何新的模型回覆之前寫成。`freeze` 會把規約、材料、提示與相關程式的 SHA-256 寫進凍結檔。凍結後的修改另寫補記或裁定紀錄，不覆寫原規約。

**每次呼叫互相獨立。** 每次都是新的對話、不帶工具，透過訂閱的命令列執行。原始回覆、提示雜湊、模型與時間都保存成收據。有效回覆不重抽，也不人工修飾。

**失敗和答錯分開算。** 格式失敗、傳輸失敗、額度中止與答錯各自統計。

**角色分開。** 寫稿者、出題者、帳本製作者、覆核者、裁定者與判讀者使用彼此獨立的上下文，看不到不該看的檔案。

## 實驗一：量尺校準

這項實驗問的是：評測方法分不分得出已知的差異。

**材料。** 三款耳機的 10 筆目標事實。每款有一份基準稿，每筆事實再衍生條件移到文末、條件刪除兩個版本，其中 6 筆另有條件寫錯的版本，每款另有一份只改用詞的版本，合計 32 份文案。題目 29 題，包含 10 對成對題、6 題缺資料題與 3 題干擾題。製作者沒有讀過前兩輪的稿件與模型回覆。

**兩種量尺。** 新量尺每次只給一段文字和一道是非題，可見範圍有整段、單句、固定 80 字元、檢索第一段四種。舊量尺沿用前兩輪的五款選擇題。

**判讀者。** Claude Sonnet 5.6（effort medium）與 Claude Haiku 5.5（effort low），各 456 次獨立呼叫，新量尺 284 次、舊量尺 172 次，分開報告。

在 `calibration/` 內依序執行：

```
python -X utf8 build.py
python -X utf8 check.py
python -X utf8 deterministic.py
python -X utf8 run.py plan
python -X utf8 run.py freeze
python -X utf8 run.py run --model claude-haiku-5-5 --effort low --workers 5
python -X utf8 run.py score --model claude-haiku-5-5 --effort low
```

`build.py` 產生材料，`check.py` 做自我檢查。`deterministic.py` 另外推導每一格是否看得到數字與條件，和製作者寫的預期逐格比對，不一致的地方在看模型結果之前裁定。`run.py plan` 列出工作清單，`freeze` 凍結，`run` 呼叫模型，`score` 計分。

`run` 可以用 `--limit` 限制這次的呼叫次數，用 `--instrument new|old|all` 選量尺。`--smoke` 是凍結前的連線檢查，收據另外存放，累計最多 8 次呼叫。

通過條件在執行前訂好，每個判讀者各自判定。Haiku 四項都通過，Sonnet 在固定 80 字元切法差一筆事實。依規約，實驗二的推論因此只用整段、單句與檢索第一段，門檻沒有調整，也沒有重跑。

## 實驗二：增益前測

這項實驗問的是：一般指令已經做到多少，方法與工程各多給了什麼。

**頁面。** 空氣清淨機、行動電源、路由器各 4 頁，共 12 頁，都沒有用在方法與程式的開發。每頁選一個帶條件數字集中的區塊，主文以 120 到 400 字元為準。

**標準答案帳本。** 每頁由一位製作者依快照建立帳本與題目，再由另一位覆核者逐筆核對原文。帳本與題目不給任何寫稿者看。

**組別。** A 是原稿，B0、B1、B2、B3、C 用不同的提示寫稿，D 由 Agent 執行完整 Skill。各組拿到同一份來源文字與同一個字數上限，也就是主文的 1.2 倍，下限 200、上限 450。除了 A，每組每頁獨立生成 3 次，合計 228 份稿。

在 `e2/` 內的流程分成五段。

**1. 生成提示組的稿件。** `gen.py` 負責 B0、B1、B2、B3、C，模型是 Claude Sonnet 5.6（effort medium）。`run` 可以用 `--arms`、`--pages`、`--limit` 只跑一部分。

```
python -X utf8 gen.py plan
python -X utf8 gen.py freeze
python -X utf8 gen.py run --workers 5
```

**2. 執行完整 Skill。** `setup` 為每頁每次生成建立工作資料夾，只放頁面快照、範圍與字數上限。Agent 逐一執行後，`collect` 收回定稿。

```
python -X utf8 dsetup.py setup
python -X utf8 dsetup.py collect
```

**3. 盲審裁定。** 程式認不出的改寫說法、查不到來源的數字與新增的無據主張，交給看不到組別的裁定者。`export` 把每頁的稿件打亂成兩包，並輸出空白的答案範本。裁定者的指認必須逐字存在於稿件。`import` 驗證答案後套用。

```
python -X utf8 adjudicate.py export
python -X utf8 adjudicate.py import
```

研究包的計分鎖定在計分當時的套件版本。套件之後修過三項不影響計分的小問題，所以下面第 4、5 步的命令若要在現有研究包上重算，請改從研究包根目錄用 `python -X utf8 frozen_kit.py e2/score.py summary` 這種寫法執行，它會載入研究包裡保存的那一版套件。

**4. 計算成稿指標。** 這一步不呼叫模型。`lint` 算條件與數字的檢查，`verify` 算切段與檢索，並把稿件放回整頁，用約 400 與 800 字元的切段再算一次。`summary` 彙整各組比較。

```
python -X utf8 score.py lint
python -X utf8 score.py verify
python -X utf8 score.py summary
```

**5. 模型判讀。** `plan` 產生要問的格子，`freeze` 凍結，`run` 呼叫模型，`score` 計分，最後重跑 `score.py summary` 併入彙總。

```
python -X utf8 read.py plan --views whole,sentence,bm25_1
python -X utf8 read.py freeze
python -X utf8 read.py run --model claude-haiku-5-5 --effort low --workers 5
python -X utf8 read.py score --model claude-haiku-5-5 --effort low
python -X utf8 score.py summary
```

判讀的完整計畫已經凍結（每個模型 12,597 格，去重後 8,848 次呼叫），受訂閱額度限制只執行了三批：Haiku 5.5 單句（全部三次生成，3,931 次）、Haiku 5.5 整段（第一次生成，1,547 次）、Sonnet 5.6 單句（第一次生成，在 862／1,533 次時額度用完而停止）。Haiku 的兩批完整且沒有失敗；Sonnet 的命令列批次沒有任何一頁完整，彙總標為資料未到，另以 `sonnet_partial.py` 做描述性統計。之後改用工作階段的子代理把 Sonnet 單句第一次生成的 1,533 題分 144 批全部重跑（`agent_read.py`），另存為判讀者 `claude-sonnet-5-6-medium-agent`，不與命令列收據合併計分；這種跑法答「是」的比例比命令列高 3.8 個百分點，細節在研究包的 `decisions.md`。兩個模型的 `bm25_1`、整段的第二與第三次生成尚未執行。

**怎麼比較。** 以頁為單位，同頁三次生成先平均，12 頁就是 12 個樣本。報平均差、以頁重抽 10,000 次的 95% 區間、符號翻轉檢定、各品類結果，以及逐一移除單頁後的範圍。

判定規則事先訂好：95% 區間不含 0 且平均差至少 10 個百分點，記為優於或劣於；90% 區間完全落在正負 10 個百分點內，記為相當；其餘記為未定。

主要結果是模型只看單句時的成對正確率。條件與數字同句率只當過程指標，因為方法組本來就被要求這樣寫。

## 用自己的頁面重做

需要準備四樣東西。

**頁面清單。** 選沒有用在調整方法的頁面，並在看到內容細節之前定案。每頁用 `gpk capture` 存快照，再用 `gpk ledger init` 選出主文與補充資料。頁數要看頁與頁之間差多少，我們的 12 頁只夠當前測。

**標準答案帳本與覆核。** 每頁由一人建立 `facts.json` 與 `probes.json`，通過 `gpk ledger check` 與 `gpk probes check`，再由另一人對照原文覆核，修改與分歧都留紀錄。覆核時逐對檢查題目：把條件從文字裡拿掉，讀者會不會把否定題答成有依據。不會的話，這對題量不出條件有沒有保留。

**各組指令。** 至少要有一組自然提問、一組強提示，以及你要檢驗的做法。所有組別使用同樣的來源文字、字數上限與模型。少了強提示這一組，很容易把「提示寫得比較清楚」的效果算到方法頭上。

**判讀模型。** 先用已知差異的文案校準，確認它分得出條件貼著、分離、缺漏與寫錯，再拿來比較各組。可以用 `gpk verify --reader claude` 執行，先用 `--limit 0` 試算呼叫次數。

稿件的措辭和帳本不同時，程式會低估它。比較之前，請由看不到組別的人補上 `maps/<稿件名>.json` 的逐字指認，並同時保留指認前後的數字。
