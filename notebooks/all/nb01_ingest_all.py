# 全文学版: 青空文庫の作品一覧（拡張版）を取り込み、bronze_works に保存する
import io, os, re, time, json, zipfile, datetime
import requests
import pandas as pd

RAW = "/lakehouse/default/Files/raw"
os.makedirs(f"{RAW}/texts", exist_ok=True)
UA = {"User-Agent": "aozora-poetry-fabric/0.1 (Zenn Fabric contest; contact via Zenn)"}

LIST_URL = "https://www.aozora.gr.jp/index_pages/list_person_all_extended_utf8.zip"
blob = requests.get(LIST_URL, headers=UA, timeout=120).content
with open(f"{RAW}/list_person_all_extended_utf8.zip", "wb") as f:
    f.write(blob)
zf = zipfile.ZipFile(io.BytesIO(blob))
works = pd.read_csv(zf.open(zf.namelist()[0]), dtype=str, encoding="utf-8-sig").fillna("")

COLS = ["work_id","title","title_yomi","title_sort","subtitle","subtitle_yomi","original_title","first_appearance",
"ndc","kana_type","work_copyright","published","updated","card_url","person_id","last_name","first_name",
"last_name_yomi","first_name_yomi","last_name_sort","first_name_sort","last_name_roman","first_name_roman",
"role","born","died","person_copyright","src1_title","src1_publisher","src1_year","src1_input_ed","src1_proof_ed",
"src1_parent_title","src1_parent_publisher","src1_parent_year","src2_title","src2_publisher","src2_year",
"src2_input_ed","src2_proof_ed","src2_parent_title","src2_parent_publisher","src2_parent_year","inputter",
"proofreader","text_url","text_updated","text_encoding","text_charset","text_revisions","html_url",
"html_updated","html_encoding","html_charset","html_revisions"]
assert len(COLS) == len(works.columns), (len(COLS), len(works.columns))
works.columns = COLS
spark.createDataFrame(works).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable("bronze_works")
print("bronze_works rows:", len(works))


# CELL: 文学（NDC 911〜919）・著作権なし・著者行に絞り、本文の zip を取得して bronze_texts_all に保存する（取得済みの zip は使い回す）
target = works[works.ndc.str.contains(r"91[1-9]") & (works.work_copyright == "なし") & (works.role == "著者")]
target = target.drop_duplicates("work_id")
print("target works:", len(target))

def fetch(row):
    url = row.text_url
    rec = {"work_id": row.work_id, "text_url": url, "status": "", "text": "", "fetched_at": datetime.datetime.utcnow().isoformat()}
    if not url.endswith(".zip"):
        rec["status"] = "no_zip"
        return rec
    path = f"{RAW}/texts/{row.work_id}.zip"
    try:
        if os.path.exists(path):
            data = open(path, "rb").read()
        else:
            time.sleep(1.0)  # 青空文庫のサーバーに負荷をかけないよう 1 秒に 1 件
            r = SESSION.get(url, headers=UA, timeout=(10, 30))   # 接続10秒・読み込み30秒で打ち切る
            r.raise_for_status()
            data = r.content
            with open(path, "wb") as f:
                f.write(data)
        z = zipfile.ZipFile(io.BytesIO(data))
        name = [n for n in z.namelist() if n.lower().endswith(".txt")][0]
        raw = z.read(name)
        for enc in ("cp932", "utf-8"):
            try:
                rec["text"] = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        rec["status"] = "ok" if rec["text"] else "decode_error"
    except Exception as e:
        rec["status"] = "error: " + type(e).__name__
    return rec

# 止まりかけたら打ち切る: 連続失敗・時間上限で止め、途中経過を Files に書く（2026-12-06 の空回りの対策）
SESSION = requests.Session()
import threading
LAST_TICK = [time.time()]
def _watchdog():
    # 10分間1件も進まなければ、途中経過を書いて自分で終わる（容量の空回りを防ぐ）
    while True:
        time.sleep(60)
        if time.time() - LAST_TICK[0] > 600:
            with open("/lakehouse/default/Files/ingest_progress.json", "w") as f:
                json.dump({"watchdog": "10分間進まなかったので終了", "at": datetime.datetime.utcnow().isoformat()}, f)
            os._exit(1)
threading.Thread(target=_watchdog, daemon=True).start()
PROGRESS = "/lakehouse/default/Files/ingest_progress.json"
T0, MAX_SEC, MAX_FAIL = time.time(), 50 * 60, 20   # 1回50分で区切る（トークンの期限 約1時間の前に終える。続きは次の実行で）
recs, fails, stop_reason = [], 0, ""
COUNTS, FIRST = {}, [True]
def flush(batch):
    pdf = pd.DataFrame(batch)
    for k, v in pdf.status.value_counts().items(): COUNTS[k] = COUNTS.get(k, 0) + int(v)
    spark.createDataFrame(pdf).write.mode("overwrite" if FIRST[0] else "append").format("delta").option("overwriteSchema", "true").saveAsTable("bronze_texts_all")
    FIRST[0] = False
for i, r in enumerate(target.itertuples(), 1):
    rec = fetch(r)
    LAST_TICK[0] = time.time()
    recs.append(rec)
    if len(recs) >= 500:          # 500件ずつ Delta 表に追記する（一度に書くと Spark が落ちる。2026-12-06）
        flush(recs); recs = []
    fails = fails + 1 if rec["status"].startswith("error") else 0
    if i % 100 == 0 or fails:
        with open(PROGRESS, "w") as f:
            json.dump({"done": i, "target": len(target), "fails_in_row": fails, "last_status": rec["status"],
                       "elapsed_min": round((time.time() - T0) / 60, 1), "at": datetime.datetime.utcnow().isoformat()}, f)
    if fails >= MAX_FAIL:
        stop_reason = f"{MAX_FAIL} 件続けて失敗: {rec['status']}"; break
    if time.time() - T0 > MAX_SEC:
        stop_reason = "50分の区切り（続きは次の実行）"; break
print("stop_reason:", stop_reason or "なし（全件）")
if recs: flush(recs)
summary = COUNTS
print("bronze_texts:", summary)
with open("/lakehouse/default/Files/run_summary_01_all.json", "w") as f:
    json.dump({"bronze_works": len(works), "target": len(target), "texts": summary, "stop_reason": stop_reason}, f, ensure_ascii=False)

if stop_reason and not stop_reason.startswith("50分"):
    raise RuntimeError("取り込みを途中で打ち切った: " + stop_reason)
