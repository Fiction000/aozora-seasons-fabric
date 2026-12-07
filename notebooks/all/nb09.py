# CELL: 本文を整える関数と、形式を分ける関数（ローカルで 150 作品の見本を見て調整したもの）
import re, statistics, io, json
import pandas as pd
from types import SimpleNamespace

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
SEASON_CSV = """season,word,variants,note
春,春,,季節名
春,桜,櫻|さくら,
春,梅,,
春,菜の花,菜の花|菜種,
春,蝶,,
春,霞,かすみ,
春,鶯,うぐひす|うぐいす,
春,雲雀,ひばり,
春,燕,つばめ|つばくら,
春,蛙,かはづ|かわず,
春,朧,おぼろ,
春,花見,,
春,椿,つばき,
春,蒲公英,たんぽぽ,
春,彼岸,,春の彼岸を想定（秋の彼岸と区別できない）
春,雛,,
春,若葉,,初夏とも
春,陽炎,かげろふ|かげろう,
夏,夏,,季節名
夏,蝉,蟬|せみ,
夏,蛍,螢|ほたる,
夏,紫陽花,あぢさゐ|あじさい,
夏,向日葵,ひまわり|ひまはり,
夏,朝顔,あさがほ|あさがお,秋の季語でもある
夏,五月雨,さみだれ,
夏,梅雨,,「つゆ」は露と紛れるため漢字のみ数える
夏,夕立,,
夏,雷,かみなり,
夏,入道雲,,
夏,青葉,,
夏,蚊,,
夏,扇,扇子|うちわ|団扇,
夏,汗,,
夏,祭,まつり,
夏,花火,はなび,
夏,炎天,,
秋,秋,,季節名
秋,紅葉,もみぢ|もみじ,
秋,月見,,
秋,名月,,
秋,虫の音,虫の声|蟲,
秋,蟋蟀,こほろぎ|こおろぎ,
秋,鈴虫,,
秋,蜻蛉,とんぼ|とんばう,
秋,芒,すすき,「薄」は「薄い」と紛れるため数えない
秋,萩,,
秋,菊,,
秋,稲,稲穂|刈田,
秋,露,,
秋,霧,,
秋,野分,のわき,
秋,柿,,
秋,落葉,落ち葉|おちば,冬の季語とする歳時記もある
秋,夜長,,
冬,冬,,季節名
冬,雪,,
冬,霜,,
冬,氷,こほり|こおり,
冬,木枯,木枯し|凩|こがらし,
冬,時雨,しぐれ,
冬,枯野,,
冬,炬燵,こたつ,
冬,火鉢,,
冬,吹雪,ふぶき,
冬,霙,みぞれ,
冬,大晦日,,
冬,寒,,「寒」の一字は熟語にも当たるため注意
冬,北風,,
冬,水仙,,
冬,山茶花,さざんか|さざんくわ,
冬,正月,元日|元旦|初春,新年（冬に含める）
"""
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



# 全作品版: 整形・ジャンル・季節語（文字列一致と形態素解析）・心情語の共起を1回で数える
import subprocess, sys, os, zipfile, urllib.request, json
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "fugashi"], check=True)
from fugashi import GenericTagger
from concurrent.futures import ProcessPoolExecutor
import multiprocessing as mp
import pandas as pd

CACHE = "/lakehouse/default/Files/unidic"
DICT_NAME = "novel"
METHOD = "形態素解析（近代口語小説UniDic）"
EMO = ["孤独", "寂しい", "悲しい", "苦しい", "憂い", "愁い", "涙", "泣く", "嘆く", "死ぬ", "死", "悲しみ",
       "寂しさ", "恋", "恋しい", "哀れ", "侘しい", "切ない", "悩む", "苦しみ"]   # 心情語（自作、語彙素）

def dict_dir():
    d = f"/tmp/unidic-{DICT_NAME}"
    if not os.path.exists(f"{d}/sys.dic"):
        z = f"{CACHE}/unidic-{DICT_NAME}-v202512.zip"
        if not os.path.exists(z):
            urllib.request.urlretrieve(f"https://clrd.ninjal.ac.jp/unidic_archive/2512/unidic-{DICT_NAME}-v202512.zip", z)
        zipfile.ZipFile(z).extractall(d)
    return d

def genre_of(ndc, form911):
    if "913" in ndc: return "小説"
    if "911" in ndc: return form911          # 詩・短歌・和歌・俳句・評論・日記・随筆（詩歌版の分類）
    if "912" in ndc: return "戯曲"
    if "914" in ndc: return "随筆"
    return "その他の文学"

_T = None; _SINGLE = {}; _MULTI = {}
def _init(d, single, multi):
    global _T, _SINGLE, _MULTI
    _T = GenericTagger(f"-d {d} -r {d}/dicrc"); _SINGLE, _MULTI = single, multi

def _lem(w):
    return w.feature[7] if len(w.feature) > 7 and w.feature[7] not in ("*", "") else w.surface


MOODS = {  # 作品の気分（自作の語彙素リスト。Kotori の「静か・ふしぎ・余韻」の分け方を参考に4つ）
    "孤独・哀しみ": ["孤独", "寂しい", "寂しさ", "侘しい", "悲しい", "悲しみ", "涙", "泣く", "憂い", "哀れ", "独り"],
    "陽気・明るさ": ["笑う", "嬉しい", "楽しい", "愉快", "喜ぶ", "喜び", "賑やか", "明るい", "朗らか", "陽気"],
    "幻想・ふしぎ": ["夢", "幻", "不思議", "妖精", "魔法", "神秘", "幻想", "奇妙", "怪しい"],
    "不穏・恐れ": ["恐ろしい", "怖い", "不気味", "恐怖", "殺す", "血", "闇"]}
MOOD_OF = {w: m for m, ws in MOODS.items() for w in ws}
_T = None; _SINGLE = {}; _MULTI = {}
def _init(d, single, multi):
    global _T, _SINGLE, _MULTI
    _T = GenericTagger(f"-d {d} -r {d}/dicrc"); _SINGLE, _MULTI = single, multi
def _lem(w):
    return w.feature[7] if len(w.feature) > 7 and w.feature[7] not in ("*", "") else w.surface

def analyze(args):
    """1作品: 季節語の位置（書き出し1割・結末1割）、気分の語、季節語を含む短い一文の例。"""
    work_id, body = args
    lines = body.split("\n")
    toks = [[(_lem(w), w.surface) for w in _T(ln)] for ln in lines]
    total = sum(len(t) for t in toks) or 1
    pos, head, tail, mood, ex = 0, {}, {}, {}, {}
    for li, T in enumerate(toks):
        L = [a for a, _ in T]
        for a in L:
            if a in MOOD_OF: mood[MOOD_OF[a]] = mood.get(MOOD_OF[a], 0) + 1
        i = 0
        while i < len(L):
            hit = next(((_MULTI[tuple(L[i:i + k])], k) for k in (4, 3, 2) if tuple(L[i:i + k]) in _MULTI), None)
            if hit: (word, season), step = hit
            elif L[i] in _SINGLE: (word, season), step = _SINGLE[L[i]], 1
            else: i += 1; continue
            r = (pos + i) / total
            if r < 0.1: head[season] = head.get(season, 0) + 1
            if r >= 0.9: tail[season] = tail.get(season, 0) + 1
            if season not in ex:
                for sent in lines[li].replace("。", "。\n").split("\n"):
                    if word in sent and 8 <= len(sent.strip()) <= 60:
                        ex[season] = (word, sent.strip()); break
            i += step
        pos += len(L)
    return work_id, head, tail, mood, ex, total

# ---- 作品表（silver_works_all）と文字列一致の季節語 ----
works = spark.table("bronze_works").toPandas()
works = works[works.role == "著者"].drop_duplicates("work_id")
W = {r.work_id: r for r in works.itertuples()}
rows, hits_rows, bodies = [], [], []
# 本文は一度に全部読まず、1件ずつ流して読む（13,000作品をまとめて読むと Spark のドライバーが落ちる）
for t in spark.table("bronze_texts_all").where("status = 'ok'").select("work_id", "text").toLocalIterator():
    w = W.get(t.work_id)
    if w is None: continue
    r = SimpleNamespace(**w._asdict(), text=t.text)
    body = clean(r.text)
    f = features(body)
    form911 = classify(f, r.title, r.src1_title) if "911" in r.ndc else ""
    g = genre_of(r.ndc, form911)
    born = r.born[:4] if isinstance(r.born, str) and r.born[:4].isdigit() else None
    rows.append(dict(work_id=r.work_id, title=r.title, author=f"{r.last_name}{r.first_name}", born_year=int(born) if born else None,
                     ndc=r.ndc, genre=g, chars=f["chars"], n_lines=f["n_lines"]))
    if g in ("評論", "日記・随筆", "不明"):   # 詩歌の中の評論・日記は数えない（詩歌版と同じ）
        continue
    for (word, season), n in count_words(body).items():
        hits_rows.append(dict(work_id=r.work_id, word=word, season=season, hits=n, method="文字列一致"))
    bodies.append((r.work_id, body))
silver = pd.DataFrame(rows)
print("works:", len(silver), silver.genre.value_counts().to_dict(), "chars:", int(silver.chars.sum()))


d = dict_dir()
t0 = GenericTagger(f"-d {d} -r {d}/dicrc")
single, multi = {}, {}
for s_, word, season in surface:
    tk = [_lem(w) for w in t0(s_)]
    (single if len(tk) == 1 else multi).setdefault(tk[0] if len(tk) == 1 else tuple(tk), (word, season))
pos_rows, mood_rows, ex_rows, len_rows = [], [], [], []
with ProcessPoolExecutor(max_workers=max(1, os.cpu_count() - 1), initializer=_init, initargs=(d, single, multi), mp_context=mp.get_context("fork")) as exe:
    for work_id, head, tail, mood, ex, total in exe.map(analyze, bodies, chunksize=8):
        pos_rows += [dict(work_id=work_id, part="書き出し", season=k, hits=v) for k, v in head.items()]
        pos_rows += [dict(work_id=work_id, part="結末", season=k, hits=v) for k, v in tail.items()]
        mood_rows += [dict(work_id=work_id, mood=k, hits=v) for k, v in mood.items()]
        ex_rows += [dict(work_id=work_id, season=k, word=w, sentence=s2) for k, (w, s2) in ex.items()]
        len_rows.append(dict(work_id=work_id, tokens=total))
def save(pdf, name):
    spark.createDataFrame(pdf).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable(name)
save(pd.DataFrame(pos_rows), "silver_position_all"); save(pd.DataFrame(mood_rows), "silver_mood_all")
save(pd.DataFrame(ex_rows), "silver_examples_all"); save(pd.DataFrame(len_rows), "silver_tokens_all")

# ---- 出版年代（初出の年） ----
spark.sql("""CREATE OR REPLACE TEMP VIEW era_works AS
SELECT w.work_id, w.genre, w.author, CAST(regexp_extract(f.fa, '(1[89][0-9][0-9])', 1) AS INT) AS year
FROM silver_works_all w LEFT JOIN (SELECT work_id, first(first_appearance) AS fa FROM bronze_works WHERE role = '著者' GROUP BY work_id) f ON w.work_id = f.work_id""")
q = lambda s: [r.asDict() for r in spark.sql(s).collect()]
ERA = "CASE WHEN year IS NULL OR year = 0 THEN '不明' WHEN year < 1912 THEN '明治' WHEN year < 1926 THEN '大正' WHEN year < 1945 THEN '昭和戦前' ELSE '戦後' END"
out = {
 "era_works": q(f"SELECT {ERA} AS era, genre, COUNT(*) AS works FROM era_works GROUP BY 1, 2"),
 "era_hits": q(f"""SELECT {ERA} AS era, e.genre, h.season, SUM(h.hits) AS hits FROM silver_hits_all h JOIN era_works e ON h.work_id = e.work_id
                  WHERE h.method LIKE '形態素%' GROUP BY 1, 2, 3"""),
 "position": q("""SELECT w.genre, p.part, p.season, SUM(p.hits) AS hits, COUNT(DISTINCT p.work_id) AS works
                 FROM silver_position_all p JOIN silver_works_all w ON p.work_id = w.work_id GROUP BY 1, 2, 3"""),
 "last_season": q("""SELECT genre, season, COUNT(*) AS works FROM (
                       SELECT p.work_id, w.genre, p.season, ROW_NUMBER() OVER (PARTITION BY p.work_id ORDER BY p.hits DESC, p.season) AS rn
                       FROM silver_position_all p JOIN silver_works_all w ON p.work_id = w.work_id WHERE p.part = '結末') WHERE rn = 1 GROUP BY 1, 2"""),
 "mood_season": q("""WITH m AS (SELECT mm.work_id, mm.mood, mm.hits * 1000.0 / t.tokens AS r FROM silver_mood_all mm JOIN silver_tokens_all t ON mm.work_id = t.work_id),
                     top AS (SELECT work_id, mood FROM (SELECT work_id, mood, ROW_NUMBER() OVER (PARTITION BY work_id ORDER BY r DESC) rn FROM m) WHERE rn = 1)
                     SELECT w.genre, top.mood, h.season, SUM(h.hits) AS hits, COUNT(DISTINCT h.work_id) AS works
                     FROM top JOIN silver_hits_all h ON top.work_id = h.work_id JOIN silver_works_all w ON w.work_id = top.work_id
                     WHERE h.method LIKE '形態素%' GROUP BY 1, 2, 3"""),
 "examples": q("""SELECT w.author, w.title, e.season, e.word, e.sentence FROM silver_examples_all e JOIN silver_works_all w ON e.work_id = w.work_id
                 WHERE w.author IN ('夏目漱石', '芥川竜之介', '太宰治', '森鴎外', '宮沢賢治', '北原白秋', '正岡子規', '島崎藤村', '永井荷風', '泉鏡花', '樋口一葉', '中島敦')""")}
with open("/lakehouse/default/Files/extra_summary.json", "w") as f:
    json.dump(out, f, ensure_ascii=False, default=str)
print({k: len(v) for k, v in out.items()})
