# 檔案格式

一次執行的資料夾裡，你要寫的檔案有三種必要的：`facts.json`、`probes.json`、`drafts/*.md`，以及兩種選用的：`maps/*.json` 與 `drafts/*.changes.json`。其餘由程式產生。

## facts.json

```json
{
  "schema": "gpk.ledger/1",
  "product": {"name": "", "brand": "", "model": ""},
  "scope": {"note": "", "block_ids": ["b0072", "b0088"], "note_block_ids": ["b0088"], "main_chars": 36},
  "facts": [
    {
      "id": "f01",
      "subject": "耳機", "attribute": "單次播放時間",
      "value": "7", "unit": "小時", "qualifier": "最長",
      "group": "single-play",
      "source": {"block_id": "b0088", "quote": "播放時間最高可達 7 小時"},
      "qualifier_aliases": ["最多"],
      "mentions": [{"block_id": "b0072", "quote": "7 小時"}],
      "conditions": [
        {"id": "c1", "kind": "mode", "text": "關閉主動降噪", "critical": true,
         "aliases": ["關閉降噪", "關閉 ANC"],
         "block_id": "b0088", "quote": "關閉 ANC"}
      ],
      "status": "supported", "note": ""
    }
  ],
  "ignored_numbers": [{"block_id": "b0088", "text": "100%", "reason": "測試起始電量"}],
  "gaps": [{"kind": "conflict", "text": "主文寫 400，註腳寫 520", "block_id": "b0022"}]
}
```

`scope` 由 `ledger init` 填好，不要手改。`note_block_ids` 是列為補充資料的區塊。要調整用 `ledger init` 的 `--add`、`--add-notes`、`--as-notes`、`--as-main`、`--remove`。註腳、規格列與免責聲明用 `--add-notes`，不要用 `--add`。主文的簡寫出現處可在 `mentions` 加 `"shorthand": true`。`ledger check` 的錯誤訊息以 0 起算，`mentions[0]` 是第一筆。`status` 可為 `supported`、`conflict`（原廠自相矛盾）、`unverified`（頁面主張但沒有依據）。`gaps` 的 `kind` 可為 `no_evidence`、`unresolved_footnote`、`conflict`、`ambiguous`。底線開頭的欄位（`_todo_numbers`、`_footnote_candidates`）是程式給的提示，檢查時會忽略，填完可以刪。

## probes.json

```json
{
  "schema": "gpk.probes/1",
  "probes": [
    {"id": "q01a", "pair": "q01", "kind": "threshold",
     "question": "我的充電盒還有 25% 的電，有沒有明文支持充 10 分鐘後能聽 2 小時？",
     "gold": "yes", "needs": {"fact": "f03", "conditions": ["c2"]}, "why": "門檻為至少 20%"},
    {"id": "q01b", "pair": "q01", "kind": "threshold",
     "question": "我的充電盒只剩 15% 的電，有沒有明文支持充 10 分鐘後能聽 2 小時？",
     "gold": "no", "no_reason": "not_covered",
     "needs": {"fact": "f03", "conditions": ["c2"]}, "why": "低於門檻，原廠沒有數據"},
    {"id": "q09", "kind": "missing",
     "question": "有沒有明文支持充電盒可以無線充電？",
     "gold": "no", "no_reason": "not_covered",
     "needs": {"fact": null, "conditions": []}, "why": "頁面沒有這項資料"}
  ]
}
```

`kind` 可為 `threshold`、`mode`、`aggregate`、`max_claim`、`missing`、`distractor`。

## drafts/<名稱>.md

純文字，一行一段。`original.md` 是原稿主文，由程式產生，不要改。對照稿慣用 `direct`，交付稿慣用 `kit`。

## maps/<名稱>.json（選用）

稿件用了帳本別名以外的說法，程式找不到條件時，逐字指認稿件裡的片段。片段必須真的出現在稿件中。

```json
{"facts": {"f03": {"value": "可聽 2 小時", "conditions": {"c2": "盒子還有兩成以上的電"}}}}
```

沒有數值的事實（支援某功能、不適用某機型）常常需要用 `value` 指認，程式才認得出稿件有寫到它。

只在意思確實相同時使用。用它把意思不同的說法硬對上去，等於關掉檢查。

報告的「驗證結果」會逐稿列出指認了哪些事實與條件，`report.json` 記在 `manual_maps`。改過指認要重跑 `lint` 與 `verify`，再產生報告。

## drafts/<名稱>.changes.json（選用）

```json
[
  {"fact": "f03", "issue": "i02",
   "before": "充電 10 分鐘即可播放 2 小時的音樂",
   "after": "充電盒電量至少 20% 時，充電 10 分鐘即可播放 2 小時的音樂",
   "why": "門檻原本只在註腳，單句被摘走時看不到"}
]
```

`before` 要逐字出現在原稿，`after` 要逐字出現在交付稿，否則報告會標為未能核對。新增的句子 `before` 留空字串，整句刪除的 `after` 留空字串。`issue` 填 `diagnosis.md` 的問題編號。
