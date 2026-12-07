# 全作品版の集計を JSON にして Files に書く（記事と確認用）
import json
q = lambda s: [r.asDict() for r in spark.sql(s).collect()]
out = {}
out["works"] = q("SELECT genre, COUNT(*) works, SUM(chars) chars FROM silver_works_all GROUP BY genre ORDER BY works DESC")
out["hits"] = q("""SELECT h.method, w.genre, h.season, SUM(h.hits) hits FROM silver_hits_all h JOIN silver_works_all w ON h.work_id = w.work_id
                   GROUP BY h.method, w.genre, h.season""")
out["emotion"] = q("""SELECT w.genre, e.season, SUM(e.hits) hits, SUM(e.hits_with_emotion) emo FROM silver_emotion_all e JOIN silver_works_all w ON e.work_id = w.work_id
                      GROUP BY w.genre, e.season""")
out["base"] = q("""SELECT w.genre, SUM(b.windows) windows, SUM(b.windows_with_emotion) emo FROM silver_emotion_base_all b JOIN silver_works_all w ON b.work_id = w.work_id GROUP BY w.genre""")
out["authors"] = q("""SELECT w.author, MIN(w.born_year) born, COUNT(DISTINCT w.work_id) works, h.season, SUM(h.hits) hits
                      FROM silver_hits_all h JOIN silver_works_all w ON h.work_id = w.work_id
                      WHERE h.method LIKE '形態素%' GROUP BY w.author, h.season""")
out["author_works"] = q("SELECT author, genre, COUNT(*) works, SUM(chars) chars FROM silver_works_all GROUP BY author, genre")
out["decade"] = q("""SELECT CAST(FLOOR(w.born_year/10)*10 AS INT) decade, w.genre, h.season, SUM(h.hits) hits, COUNT(DISTINCT w.work_id) works
                     FROM silver_hits_all h JOIN silver_works_all w ON h.work_id = w.work_id WHERE h.method LIKE '形態素%' GROUP BY 1, 2, 3""")
out["words"] = q("""SELECT w.genre, h.season, h.word, SUM(h.hits) hits FROM silver_hits_all h JOIN silver_works_all w ON h.work_id = w.work_id
                    WHERE h.method LIKE '形態素%' GROUP BY 1, 2, 3""")
with open("/lakehouse/default/Files/summary_all.json", "w") as f:
    json.dump(out, f, ensure_ascii=False, default=str)
print({k: len(v) for k, v in out.items()})
