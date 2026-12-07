# 出版年代（初出の年）で季節語の内訳を見る。初出に年が書かれた作品だけ
import json
spark.sql("""CREATE OR REPLACE TEMP VIEW first_pub AS
SELECT work_id, CAST(regexp_extract(first_appearance, '(1[89][0-9][0-9])', 1) AS INT) AS year
FROM (SELECT work_id, first(first_appearance) AS first_appearance FROM bronze_works WHERE role = '著者' GROUP BY work_id)""")
spark.sql("""CREATE OR REPLACE TEMP VIEW era_works AS
SELECT w.work_id, w.genre, f.year,
  CASE WHEN f.year IS NULL OR f.year = 0 THEN '不明' WHEN f.year < 1912 THEN '明治' WHEN f.year < 1926 THEN '大正'
       WHEN f.year < 1945 THEN '昭和戦前' ELSE '戦後' END AS era
FROM silver_works_all w LEFT JOIN first_pub f ON w.work_id = f.work_id""")
q = lambda s: [r.asDict() for r in spark.sql(s).collect()]
out = {"works": q("SELECT era, genre, COUNT(*) AS works FROM era_works GROUP BY era, genre"),
       "hits": q("""SELECT e.era, e.genre, h.season, SUM(h.hits) AS hits FROM silver_hits_all h JOIN era_works e ON h.work_id = e.work_id
                    WHERE h.method LIKE '形態素%' GROUP BY e.era, e.genre, h.season""")}
with open("/lakehouse/default/Files/era_summary.json", "w") as f:
    json.dump(out, f, ensure_ascii=False, default=str)
print({k: len(v) for k, v in out.items()})
