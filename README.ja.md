# GEO for Ecommerce

[English](README.md) · [繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md) · **日本語**

**競合の商品ページを読んだ AI が答えられて、自社のページでは答えられない質問は何ですか？**

商品 URL をエージェントに渡すと、購入者の疑問に沿って競合と比較し、自社の仕様に基づいた商品説明と FAQ、仕入先への確認事項をまとめます。

## 商品を一つ選んで試す

**Python 3.10 以上**を用意し、Claude Code または Codex でプロジェクトを開きます。URL の代わりに商品情報を直接入力しても構いません。

> 当社のライトは弱で最長 8 時間、強で最長 3 時間。電池は別売りです。競合品は 450 g で電池付き。AI 検索で購入者の質問に答えられるように商品説明を書き直してください。仕入先に確認することはありますか？

### 仕様を購入者の言葉で伝える

| 購入者の質問 | 自社商品 | 競合商品 |
|---|---|---|
| 電池は付属しますか？ | 別売り | 付属 |
| 最大の明るさで 8 時間使えますか？ | 最長 3 時間 | 記載なし |
| 重さはどれくらいですか？ | **仕入先に確認** | 450 g |

**商品説明**

> 長時間使いたいときは弱モードで最長 8 時間。明るさを優先するなら強モードで最長 3 時間点灯します。電池は別売りです。

**FAQ · 一番明るい設定でも 8 時間使えますか？**  
強モードでは最長 3 時間です。最長 8 時間使うには弱モードを選んでください。

次に仕入先に確認するのは、この型番の本体重量です。回答をもらえば、購入者が比較に使う情報を一つ補えます。

## 5 つの質問で比較する

```sh
python -B -X utf8 skills/lslabs-geo-for-ecommerce/scripts/compare.py skills/lslabs-geo-for-ecommerce/examples/comparison.json --out trial
```

[サンプル](skills/lslabs-geo-for-ecommerce/examples/comparison.json)で自社の商品情報から答えられるのは **5 問中 3 問**。重量の記載は競合のみで、雨の中で使えるかは両社とも記載がありません。

各回答の根拠は `trial/matrix.json` で確認できます。`trial/share.md` を編集担当者に渡し、更新後に同じ質問でもう一度確認しましょう。

[比較の仕組み](skills/lslabs-geo-for-ecommerce/comparison.md) · [一括チェックの例](EXAMPLES.md) · [開発に参加](CONTRIBUTING.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/)
