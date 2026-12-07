# CELL: 青空文庫の作品一覧（拡張版）を取り込み、bronze_works に保存する
import io, os, re, time, json, zipfile, datetime
import requests
import pandas as pd

RAW = "/lakehouse/default/Files/raw"
os.makedirs(f"{RAW}/texts", exist_ok=True)
UA = {"User-Agent": "aozora-poetry-fabric/0.1 (Zenn Fabric contest)"}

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

# CELL: 詩歌（NDC 911）・著作権なし・著者行に絞り、本文の zip を取得して bronze_texts に保存する
target = works[works.ndc.str.contains("911") & (works.work_copyright == "なし") & (works.role == "著者")]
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
            r = requests.get(url, headers=UA, timeout=60)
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

recs = [fetch(r) for r in target.itertuples()]
texts = pd.DataFrame(recs)
spark.createDataFrame(texts).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable("bronze_texts")
summary = texts.status.value_counts().to_dict()
print("bronze_texts:", summary)
with open("/lakehouse/default/Files/run_summary_01.json", "w") as f:
    json.dump({"bronze_works": len(works), "target": len(target), "texts": summary}, f, ensure_ascii=False)
