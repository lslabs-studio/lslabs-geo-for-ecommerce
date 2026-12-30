# GEO for Ecommerce

[English](README.md) · [繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md) · **日本語**

**商品説明に使う数値が、どの型番の資料に載っているかを確認します。** あるライトは弱で最長 8 時間、強で最長 3 時間点灯します。競合製品の重さは 450 g です。自社の説明文にもこの重さを書けるでしょうか。

オフラインで引用行を原文と照合し、自社と競合の資料を分け、原稿に新たに加わった数値と単位を抽出します。質問の選定、引用が質問に答えているかの判断、執筆は編集者かエージェントが担当します。検索順位や AI による引用、推薦は測定しません。

## サンプルを試す

ダウンロードしたプロジェクトのルートで実行します。Python 3.10 以上の標準ライブラリだけで動作します。アカウントや Node.js は不要です。

```sh
python skills/lslabs-geo-for-ecommerce/scripts/compare.py --example --out trial
```

[架空のライトの例](skills/lslabs-geo-for-ecommerce/examples/comparison.json)では、**5 問中 3 問**に自社の資料から引用を付けています。電池が付属するか、弱と強でそれぞれ何時間使えるかの 3 問です。重量の記載は競合のみで、雨天で使えるかはどちらにも書かれていません。

- `trial/matrix.json` で各行の出典を確認します。`supported` は原文に同じ行があることを示します。その行が質問に答えているかは別途判断してください。
- `trial/source-copy.txt` にある自社資料の抜粋を使って原稿を書き、重量は仕入先に問い合わせます。`trial/share.md` には件数の集計だけが入ります。
- 原稿 `product.md` に「450 g」と書き、上の `--out trial` を `--draft product.md` に変えて再実行します。終了コード 1 は確認が必要な数値を示します。強と弱を取り違えても、この比較と一括チェックの両方で見落とすことがあります。原文と 1 行ずつ照合するか、[台帳](EXAMPLES.md#check-a-bound-draft)に条件を記録してください。

繰り返し使う場合は、仮想環境で `python -m pip install .` を実行してください。インストール後はどのディレクトリからでも `gpk-compare --example` と `gpk --help` を実行できます。比較コマンドの表示は英語です。詳細な `gpk` コマンドの表示と、任意で使う書き換え指示は繁体字中国語です。エージェントにはリポジトリ内の [Skill フォルダ](skills/lslabs-geo-for-ecommerce/SKILL.md)を渡します。

## 用途別の入口

| 手元の資料 | 手順 |
|---|---|
| 2 つの文章や CSV を端末なしで比較 | ローカルで `tools/catalog/index.html` を開きます。[一括チェック用ツール](EXAMPLES.md)は、英語と中国語の独自ルールで単位や条件を比較します。 |
| 商品ページや保存済みの資料 | [比較手順](skills/lslabs-geo-for-ecommerce/comparison.md)に沿ってファイルを読み込みます。オンライン取得とモデル呼び出しはそれぞれ任意です。 |
| 条件付きの仕様を含む複数の原稿 | [台帳とオフライン検査](EXAMPLES.md#check-a-bound-draft)を使います。言い換え、否定、適用範囲は誤判定することがあります。 |

[12 ページの予備実験](benchmark/README.md)で、判定モデルに 1 文だけを見せたときのペア正答率は、手順を伝えた場合も Skill 全体を使った場合も 64.0% でした。執筆面での優位性は確認できていません。同じ条件で検査を繰り返したり、出典をたどったりする場合にご利用ください。

[開発に参加](CONTRIBUTING.md) · [データの扱い](SECURITY.md) · [MIT](LICENSE) · [LS-Labs](https://lslabs.tw/)
