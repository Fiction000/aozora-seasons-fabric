# aozora-seasons-fabric

青空文庫の文学12,973作品に出る季節語を数え、Microsoft Fabric で取り込みから Power BI まで処理したコードと辞書です。Zenn の記事「小説家は夏嫌いで冬派？ 近代小説と詩歌の季節感を Microsoft Fabric と青空文庫で分析してみた」で使いました。

## 中身

- `notebooks/all/` 全作品版のノートブック（取り込み `nb01_ingest_all.py`、季節語と心情語の計測 `nb05_all_analysis.py`、集計・モデル用の表 `nb06`〜`nb07`、出版年代 `nb08_era.py`、追加分析 `nb09.py`・`an4.py`）
- `notebooks/poetry/` 最初に試した詩歌版のノートブック
- `scripts/` Azure Cloud Shell から `az rest` で Fabric と Power BI を操作したスクリプト
- `dictionary/season_words.csv` 季節語の辞書（自作71語、新年は冬に含める）。心情語20語は `nb05_all_analysis.py` の `EMO` にあります

## 使うときの注意

- `<WORKSPACE_ID>` などの山かっこは、自分の環境の ID に置き換えてください
- 青空文庫の本文はこのリポジトリに入れていません。ノートブックが作品一覧と本文 zip を青空文庫から取得します
- 形態素解析には国立国語研究所の現代書き言葉UniDic（unidic-cwj-202512、GPL v2 / LGPL v2.1 / 修正BSD のトリプルライセンス）を使います。ノートブックが初回に配布元から取得し、Lakehouse に置いて使い回します（このリポジトリには入れていません）

## ライセンス

コードと辞書は MIT License です。青空文庫の作品一覧は CC BY 4.0、現代書き言葉UniDic は配布元のライセンス（GPL v2 / LGPL v2.1 / 修正BSD）に従います。

※初版（2026年12月7日）は近代口語小説UniDic（CC BY-NC-SA 4.0）で数えていましたが、商用利用できる現代書き言葉UniDic に替えて数え直しました。
