# CELL: 本文を整える関数と、形式を分ける関数（ローカルで 150 作品の見本を見て調整したもの）
import re, statistics, io, json
import pandas as pd

RUBY = re.compile(r"《[^》]*》")
NOTE = re.compile(r"［＃[^］]*］")
SEP = re.compile(r"^-{20,}$", re.M)

def clean(text):
    """青空文庫のテキストから見出し・注記・ルビ・奥付を外して本文だけにする。"""
    t = text.replace("\r\n", "\n")
    parts = SEP.split(t)
    t = parts[2] if len(parts) >= 3 else "\n".join(t.split("\n")[2:])
    t = re.split(r"\n\s*底本[：:]", t)[0]
    t = RUBY.sub("", t)
    t = NOTE.sub("", t)
    return t.replace("｜", "").replace("※", "").strip()

def features(body):
    lines = [l.strip().replace("\u3000", "") for l in body.split("\n")]
    lines = [l for l in lines if l]
    if not lines:
        return dict(n_lines=0, median_len=0.0, period_ratio=0.0, long_ratio=0.0, len_26_40=0.0, chars=0)
    lens = [len(l) for l in lines]
    return dict(
        n_lines=len(lines),
        median_len=float(statistics.median(lens)),
        period_ratio=sum("。" in l for l in lines) / len(lines),
        long_ratio=sum(n > 45 for n in lens) / len(lines),
        len_26_40=sum(26 <= n <= 40 for n in lens) / len(lines),
        chars=sum(lens),
    )

HAIKU_T = re.compile(r"(句集|俳句|発句|句帖|句稿|句抄|川柳|連句|句$)")
TANKA_T = re.compile(r"(歌集|短歌|和歌|百首|首$|歌抄|歌稿)")
CRIT_T = re.compile(r"(論|について|を読む|に与ふ|序$|」序|序文|あとがき|後記|解題|鑑賞)")
DIARY_T = re.compile(r"(日記|記$|日誌)")

def classify(f, title="", src=""):
    """本文の形（行の長さ・句点の割合）と題名・底本名で形式を分ける。"""
    if f["n_lines"] == 0:
        return "不明"
    if DIARY_T.search(title):
        return "日記・随筆"
    if (CRIT_T.search(title) and (f["period_ratio"] >= 0.3 or f["long_ratio"] >= 0.1)) or f["long_ratio"] >= 0.3 or (f["period_ratio"] >= 0.5 and f["median_len"] >= 25):
        return "評論"
    meta = f"{title} {src}"
    # 底本名の「俳句」は全集の巻名にも出るので、底本名は「句集」だけを手がかりにする
    if (HAIKU_T.search(title) or "句集" in src) and f["median_len"] <= 22 and f["long_ratio"] < 0.1:
        return "俳句"
    if TANKA_T.search(meta) and f["median_len"] <= 40:
        return "短歌・和歌"
    if f["len_26_40"] >= 0.6 and f["n_lines"] >= 10 and f["period_ratio"] < 0.1:
        return "短歌・和歌"
    return "詩"

# CELL: 季節の言葉の辞書（自作）を読み込み、長い語から先に数える
SEASON_CSV = """__SEASON_CSV__"""
lex = pd.read_csv(io.StringIO(SEASON_CSV), dtype=str).fillna("")
surface = []
for r in lex.itertuples():
    for s in [r.word] + [v for v in r.variants.split("|") if v]:
        surface.append((s, r.word, r.season))
surface.sort(key=lambda x: -len(x[0]))   # 「梅雨」を「梅」より先に数えて二重に数えない
spark.createDataFrame(lex).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable("dim_season_words")

def count_words(body):
    t = body
    hits = {}
    for s, word, season in surface:
        n = t.count(s)
        if n:
            hits[(word, season)] = hits.get((word, season), 0) + n
            t = t.replace(s, "\u25a1" * len(s))
    return hits

# CELL: silver_works（作品ごとの本文・形式・作者）と silver_word_hits（作品×季節の言葉）を作る
works = spark.table("bronze_works").toPandas()
works = works[works.role == "著者"].drop_duplicates("work_id")
texts = spark.table("bronze_texts").where("status = 'ok'").toPandas()
df = texts.merge(works, on="work_id", how="left")

rows, hits = [], []
for r in df.itertuples():
    body = clean(r.text)
    f = features(body)
    form = classify(f, r.title, r.src1_title)
    born = r.born[:4] if r.born[:4].isdigit() else None
    rows.append(dict(work_id=r.work_id, title=r.title, author=f"{r.last_name}{r.first_name}", person_id=r.person_id,
                     born_year=int(born) if born else None, kana_type=r.kana_type, src_title=r.src1_title,
                     card_url=r.card_url, form=form, body=body, **f))
    if form in ("詩", "短歌・和歌", "俳句"):
        for (word, season), n in count_words(body).items():
            hits.append(dict(work_id=r.work_id, word=word, season=season, hits=n))

silver = pd.DataFrame(rows)
spark.createDataFrame(silver).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable("silver_works")
spark.createDataFrame(pd.DataFrame(hits)).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable("silver_word_hits")
print("silver_works:", len(silver), silver.form.value_counts().to_dict())
print("silver_word_hits:", len(hits))

# CELL: gold テーブル（Power BI で見る形）を Spark SQL で作る
spark.sql("""
CREATE OR REPLACE TABLE gold_work_season AS
SELECT w.work_id, w.title, w.author, w.born_year, (FLOOR(w.born_year / 10) * 10) AS born_decade, w.form, w.chars,
       h.season, SUM(h.hits) AS hits,
       SUM(h.hits) * 1000.0 / w.chars AS hits_per_1000_chars
FROM silver_works w JOIN silver_word_hits h ON w.work_id = h.work_id
GROUP BY w.work_id, w.title, w.author, w.born_year, w.form, w.chars, h.season
""")
spark.sql("""
CREATE OR REPLACE TABLE gold_form_season AS
SELECT form, season, SUM(hits) AS hits, COUNT(DISTINCT work_id) AS works
FROM gold_work_season GROUP BY form, season
""")
spark.sql("""
CREATE OR REPLACE TABLE gold_word_rank AS
SELECT h.season, h.word, w.form, SUM(h.hits) AS hits, COUNT(DISTINCT h.work_id) AS works, COUNT(DISTINCT w.author) AS authors
FROM silver_word_hits h JOIN silver_works w ON h.work_id = w.work_id
GROUP BY h.season, h.word, w.form
""")
spark.sql("""
CREATE OR REPLACE TABLE gold_author_season AS
SELECT author, born_year, season, SUM(hits) AS hits, COUNT(DISTINCT work_id) AS works
FROM gold_work_season GROUP BY author, born_year, season
""")
summary = {t: spark.table(t).count() for t in ["silver_works", "silver_word_hits", "gold_work_season", "gold_form_season", "gold_word_rank", "gold_author_season"]}
print(summary)
display(spark.sql("SELECT form, season, hits, works FROM gold_form_season ORDER BY form, season"))
