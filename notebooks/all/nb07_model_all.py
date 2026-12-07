# 全作品版: Power BI 用の表（型をそろえ、並び順の表を足す）
for q in [
"""CREATE OR REPLACE TABLE m_works_all AS
SELECT work_id, title, author, CAST(born_year AS INT) AS born_year, CAST(FLOOR(born_year / 10) * 10 AS INT) AS born_decade,
       genre, CAST(chars AS BIGINT) AS chars FROM silver_works_all WHERE genre NOT IN ('評論', '日記・随筆', '不明')""",
"""CREATE OR REPLACE TABLE m_hits_all AS SELECT work_id, word, season, CAST(hits AS BIGINT) AS hits, method FROM silver_hits_all""",
"""CREATE OR REPLACE TABLE m_emotion_all AS SELECT work_id, season, CAST(hits AS BIGINT) AS hits, CAST(hits_with_emotion AS BIGINT) AS hits_with_emotion FROM silver_emotion_all""",
"""CREATE OR REPLACE TABLE m_emotion_base_all AS SELECT work_id, CAST(windows AS BIGINT) AS windows, CAST(windows_with_emotion AS BIGINT) AS windows_with_emotion FROM silver_emotion_base_all""",
"""CREATE OR REPLACE TABLE m_genre AS SELECT * FROM VALUES ('小説', 1), ('随筆', 2), ('詩', 3), ('短歌・和歌', 4), ('俳句', 5), ('戯曲', 6), ('その他の文学', 7) AS t(genre, genre_order)""",
"""CREATE OR REPLACE TABLE m_method AS SELECT * FROM VALUES ('文字列一致', 1), ('形態素解析（近代文語UniDic）', 2), ('形態素解析（近代口語小説UniDic）', 3), ('形態素解析（現代書き言葉UniDic）', 4) AS t(method, method_order)"""]:
    spark.sql(q)
print({t: spark.table(t).count() for t in ["m_works_all", "m_hits_all", "m_emotion_all", "m_emotion_base_all", "m_genre", "m_method"]})
display(spark.sql("SELECT method, SUM(hits) AS hits FROM m_hits_all GROUP BY method"))
