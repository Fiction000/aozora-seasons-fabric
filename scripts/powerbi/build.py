# Cloud Shell で動かす: 03_model_prep ノートブック、セマンティックモデル、レポートの定義を作る
import json, base64, sys, uuid
mode = sys.argv[1]
def b64(o):
    s = o if isinstance(o, (bytes, str)) else json.dumps(o, ensure_ascii=False, indent=1)
    if isinstance(s, str): s = s.encode()
    return base64.b64encode(s).decode()

WS = "<WORKSPACE_ID>"; LH = "<LAKEHOUSE_ID>"
if mode == "nb":
    sql = [
"""CREATE OR REPLACE TABLE m_works AS
SELECT work_id, title, author, CAST(born_year AS INT) AS born_year,
       CAST(FLOOR(born_year / 10) * 10 AS INT) AS born_decade, form,
       CAST(chars AS BIGINT) AS chars, CAST(n_lines AS BIGINT) AS n_lines
FROM silver_works WHERE form IN ('詩', '短歌・和歌', '俳句')""",
"""CREATE OR REPLACE TABLE m_hits AS
SELECT work_id, word, season, CAST(hits AS BIGINT) AS hits FROM silver_word_hits""",
"""CREATE OR REPLACE TABLE m_season AS
SELECT * FROM VALUES ('春', 1), ('夏', 2), ('秋', 3), ('冬', 4) AS t(season, season_order)""",
"""CREATE OR REPLACE TABLE m_form AS
SELECT * FROM VALUES ('詩', 1), ('短歌・和歌', 2), ('俳句', 3) AS t(form, form_order)"""]
    src = ["# Power BI 用のモデル表（型をそろえ、並び順の表を足す）\n"]
    for q in sql: src.append(f'spark.sql("""{q}""")\n')
    src.append('print({t: spark.table(t).count() for t in ["m_works", "m_hits", "m_season", "m_form"]})\n')
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": src, "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    open("03.ipynb", "w").write(json.dumps(nb, ensure_ascii=False))
    json.dump({"displayName": "03_model_prep", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb3body.json", "w"))

if mode == "nb4":
    code = r'''# 形態素解析（MeCab + 国語研 現代書き言葉UniDic）で季節語を数え直し、文字列一致と並べる表を作る
import subprocess, sys, os, zipfile, urllib.request, shutil
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "fugashi"], check=True)
from fugashi import GenericTagger
import pandas as pd

CACHE = "/lakehouse/default/Files/unidic"   # zip は Lakehouse に置いて使い回す
os.makedirs(CACHE, exist_ok=True)
DICTS = {"cwj": "形態素解析（現代書き言葉UniDic）"}   # 商用利用可（GPL/LGPL/修正BSD）
def dict_dir(name):
    z = f"{CACHE}/unidic-{name}-202512.zip"
    if not os.path.exists(z):
        urllib.request.urlretrieve(f"https://clrd.ninjal.ac.jp/unidic_archive/2512/unidic-{name}-202512.zip", z)
    d = f"/tmp/unidic-{name}"
    if not os.path.exists(f"{d}/sys.dic"):
        zipfile.ZipFile(z).extractall(d)   # 辞書はローカルディスクに展開してから読む
    return d

lex = spark.table("dim_season_words").toPandas()
surface = []
for r in lex.itertuples():
    for s in [r.word] + [v for v in r.variants.split("|") if v]:
        surface.append((s, r.word, r.season))
works = spark.table("silver_works").where("form IN ('詩', '短歌・和歌', '俳句')").select("work_id", "body").toPandas()

rows = []
for name, label in DICTS.items():
    d = dict_dir(name)
    t = GenericTagger(f"-d {d} -r {d}/dicrc")
    lem = lambda w: w.feature[7] if len(w.feature) > 7 and w.feature[7] not in ("*", "") else w.surface  # 語彙素（櫻→桜）
    single, multi = {}, {}
    for s, word, season in surface:   # 辞書の語も同じ辞書で解析して語彙素にそろえる
        toks = [lem(w) for w in t(s)]
        (single if len(toks) == 1 else multi).setdefault(toks[0] if len(toks) == 1 else tuple(toks), (word, season))
    for r in works.itertuples():
        L = [lem(w) for w in t(r.body)]
        hits, i = {}, 0
        while i < len(L):
            hit = next(((multi[tuple(L[i:i+n])], n) for n in (4, 3, 2) if tuple(L[i:i+n]) in multi), None)
            if hit: key, step = hit
            elif L[i] in single: key, step = single[L[i]], 1
            else: i += 1; continue
            hits[key] = hits.get(key, 0) + 1; i += step
        rows += [dict(work_id=r.work_id, word=w, season=s, hits=n, method=label) for (w, s), n in hits.items()]

spark.createDataFrame(pd.DataFrame(rows)).write.mode("overwrite").format("delta").option("overwriteSchema", "true").saveAsTable("silver_word_hits_morph")
spark.sql("""CREATE OR REPLACE TABLE m_hits_methods AS
SELECT work_id, word, season, CAST(hits AS BIGINT) AS hits, '文字列一致' AS method FROM silver_word_hits
UNION ALL
SELECT work_id, word, season, CAST(hits AS BIGINT) AS hits, method FROM silver_word_hits_morph""")
spark.sql("""CREATE OR REPLACE TABLE m_method AS
SELECT * FROM VALUES ('文字列一致', 1), ('形態素解析（近代文語UniDic）', 2), ('形態素解析（近代口語小説UniDic）', 3), ('形態素解析（現代書き言葉UniDic）', 4) AS t(method, method_order)""")
display(spark.sql("SELECT method, SUM(hits) AS hits FROM m_hits_methods GROUP BY method ORDER BY method"))
import json
rows = [r.asDict() for r in spark.sql("SELECT method, season, SUM(hits) AS hits FROM m_hits_methods GROUP BY method, season").collect()]
with open("/lakehouse/default/Files/method_summary.json", "w") as f:
    json.dump(rows, f, ensure_ascii=False)
'''
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "04_morph", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb4body.json", "w"))

if mode == "nb1all":
    code = open("nb01_all.py").read()
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "01b_ingest_all", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb1allbody.json", "w"))

if mode == "nb5":
    code = open("nb05_all.py").read()
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "05_all_analysis", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb5body.json", "w"))

if mode == "nb6":
    code = open("nb06.py").read()
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "06_summary_all", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb6body.json", "w"))

if mode == "nb7":
    code = open("nb07.py").read()
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "07_model_all", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb7body.json", "w"))

if mode == "nb8":
    code = open("nb08.py").read()
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "08_era", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb8body.json", "w"))

if mode == "nb9":
    code = open("nb09.py").read()
    nb = {"nbformat": 4, "nbformat_minor": 5, "cells": [{"cell_type": "code", "metadata": {}, "source": [code], "outputs": [], "execution_count": None}],
          "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"},
                       "dependencies": {"lakehouse": {"default_lakehouse": LH, "default_lakehouse_name": "lh_aozora", "default_lakehouse_workspace_id": WS}}}}
    json.dump({"displayName": "09_extra", "definition": {"format": "ipynb", "parts": [{"path": "notebook-content.ipynb", "payload": b64(nb), "payloadType": "InlineBase64"}]}}, open("nb9body.json", "w"))

def col(name, t, **kw):
    c = {"name": name, "dataType": t, "sourceColumn": name, "summarizeBy": "none"}
    c.update(kw); return c
def tbl(name, cols, measures=None, hidden=False):
    t = {"name": name, "columns": cols, "partitions": [{"name": name, "mode": "directLake",
         "source": {"type": "entity", "entityName": name, "expressionSource": "DatabaseQuery", "schemaName": "dbo"}}]}
    if measures: t["measures"] = measures
    if hidden: t["isHidden"] = True
    return t
def m(name, expr, fmt="#,0"):
    return {"name": name, "expression": expr, "formatString": fmt}

if mode == "sm":
    server, ep = sys.argv[2], sys.argv[3]
    model = {"compatibilityLevel": 1604, "model": {"culture": "ja-JP", "defaultPowerBIDataSourceVersion": "powerBI_V3",
      "expressions": [{"name": "DatabaseQuery", "kind": "m", "expression": f'let\n    database = Sql.Database("{server}", "{ep}")\nin\n    database'}],
      "tables": [
        tbl("m_works", [col("work_id", "string"), col("title", "string"), col("author", "string"), col("born_year", "int64"),
                        col("born_decade", "int64"), col("form", "string"), col("chars", "int64", summarizeBy="sum"), col("n_lines", "int64", summarizeBy="sum")],
            [m("作品数", "DISTINCTCOUNT(m_works[work_id])"), m("総字数", "SUM(m_works[chars])")]),
        tbl("m_hits", [col("work_id", "string"), col("word", "string"), col("season", "string"), col("hits", "int64", summarizeBy="sum")],
            [m("季節語数", "SUM(m_hits[hits])"),
             m("千字あたり季節語", "DIVIDE([季節語数] * 1000, [総字数])", "0.00"),
             m("季節語の割合", "DIVIDE([季節語数], CALCULATE([季節語数], ALL(m_season)))", "0.0%"),
             m("季節語のある作品の割合", "DIVIDE(DISTINCTCOUNT(m_hits[work_id]), [作品数])", "0.0%")]),
        tbl("m_season", [col("season", "string", sortByColumn="season_order"), col("season_order", "int64", isHidden=True)]),
        tbl("m_form", [col("form", "string", sortByColumn="form_order"), col("form_order", "int64", isHidden=True)]),
        tbl("m_hits_methods", [col("work_id", "string"), col("word", "string"), col("season", "string"), col("hits", "int64", summarizeBy="sum"), col("method", "string")],
            [m("季節語数（数え方別）", "SUM(m_hits_methods[hits])"),
             m("季節語の割合（数え方別）", "DIVIDE([季節語数（数え方別）], CALCULATE([季節語数（数え方別）], ALL(m_season)))", "0.0%")]),
        tbl("m_method", [col("method", "string", sortByColumn="method_order"), col("method_order", "int64", isHidden=True)]),
        tbl("m_works_all", [col("work_id", "string"), col("title", "string"), col("author", "string"), col("born_year", "int64"), col("born_decade", "int64"),
                            col("genre", "string"), col("chars", "int64", summarizeBy="sum")],
            [m("作品数（全作品）", "DISTINCTCOUNT(m_works_all[work_id])"), m("総字数（全作品）", "SUM(m_works_all[chars])")]),
        tbl("m_hits_all", [col("work_id", "string"), col("word", "string"), col("season", "string"), col("hits", "int64", summarizeBy="sum"), col("method", "string")],
            [m("季節語数（全作品）", "SUM(m_hits_all[hits])"),
             m("季節語の割合（全作品）", "DIVIDE([季節語数（全作品）], CALCULATE([季節語数（全作品）], ALL(m_season)))", "0.0%"),
             m("千字あたり季節語（全作品）", "DIVIDE([季節語数（全作品）] * 1000, [総字数（全作品）])", "0.00")]),
        tbl("m_emotion_all", [col("work_id", "string"), col("season", "string"), col("hits", "int64", summarizeBy="sum"), col("hits_with_emotion", "int64", summarizeBy="sum")],
            [m("心情語の率（季節語の3行）", "DIVIDE(SUM(m_emotion_all[hits_with_emotion]), SUM(m_emotion_all[hits]))", "0.0%")]),
        tbl("m_emotion_base_all", [col("work_id", "string"), col("windows", "int64", summarizeBy="sum"), col("windows_with_emotion", "int64", summarizeBy="sum")],
            [m("心情語の率（全行の3行・基準）", "DIVIDE(SUM(m_emotion_base_all[windows_with_emotion]), SUM(m_emotion_base_all[windows]))", "0.0%")]),
        tbl("m_genre", [col("genre", "string", sortByColumn="genre_order"), col("genre_order", "int64", isHidden=True)])],
      "relationships": [
        {"name": "hits_works", "fromTable": "m_hits", "fromColumn": "work_id", "toTable": "m_works", "toColumn": "work_id"},
        {"name": "hits_season", "fromTable": "m_hits", "fromColumn": "season", "toTable": "m_season", "toColumn": "season"},
        {"name": "works_form", "fromTable": "m_works", "fromColumn": "form", "toTable": "m_form", "toColumn": "form"},
        {"name": "hm_works", "fromTable": "m_hits_methods", "fromColumn": "work_id", "toTable": "m_works", "toColumn": "work_id"},
        {"name": "hm_season", "fromTable": "m_hits_methods", "fromColumn": "season", "toTable": "m_season", "toColumn": "season"},
        {"name": "hm_method", "fromTable": "m_hits_methods", "fromColumn": "method", "toTable": "m_method", "toColumn": "method"},
        {"name": "ha_works", "fromTable": "m_hits_all", "fromColumn": "work_id", "toTable": "m_works_all", "toColumn": "work_id"},
        {"name": "ha_season", "fromTable": "m_hits_all", "fromColumn": "season", "toTable": "m_season", "toColumn": "season"},
        {"name": "ha_method", "fromTable": "m_hits_all", "fromColumn": "method", "toTable": "m_method", "toColumn": "method"},
        {"name": "wa_genre", "fromTable": "m_works_all", "fromColumn": "genre", "toTable": "m_genre", "toColumn": "genre"},
        {"name": "ea_works", "fromTable": "m_emotion_all", "fromColumn": "work_id", "toTable": "m_works_all", "toColumn": "work_id"},
        {"name": "ea_season", "fromTable": "m_emotion_all", "fromColumn": "season", "toTable": "m_season", "toColumn": "season"},
        {"name": "eb_works", "fromTable": "m_emotion_base_all", "fromColumn": "work_id", "toTable": "m_works_all", "toColumn": "work_id"}]}}
    parts = [{"path": "model.bim", "payload": b64(model), "payloadType": "InlineBase64"},
             {"path": "definition.pbism", "payload": b64({"version": "1.0", "settings": {}}), "payloadType": "InlineBase64"}]
    json.dump({"displayName": "sm_aozora", "description": "青空文庫の詩歌と季節の言葉（Direct Lake）", "definition": {"parts": parts}}, open("smbody.json", "w"))

S = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"
def C(e, p): return {"Column": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}
def M(e, p): return {"Measure": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}
def proj(f): 
    k = "Column" if "Column" in f else "Measure"; e = f[k]["Expression"]["SourceRef"]["Entity"]; p = f[k]["Property"]
    return {"field": f, "queryRef": f"{e}.{p}", "nativeQueryRef": p}
def title(text):
    return {"title": [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}, "text": {"expr": {"Literal": {"Value": "'" + text + "'"}}}}}]}
def visual(name, vtype, x, y, w, h, wells, t=None, sort=None):
    v = {"$schema": f"{S}/visualContainer/2.0.0/schema.json", "name": name, "position": {"x": x, "y": y, "z": 0, "width": w, "height": h, "tabOrder": 0},
         "visual": {"visualType": vtype, "query": {"queryState": {k: {"projections": [proj(f) for f in fs]} for k, fs in wells.items()}}, "drillFilterOtherVisuals": True}}
    if sort: v["visual"]["query"]["sortDefinition"] = {"sort": [{"field": sort, "direction": "Descending"}], "isDefaultSort": True}
    if t: v["visual"]["visualContainerObjects"] = title(t)
    return v


def _src(e): return {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": None}}
def f_notblank(e, p):
    c = {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": p}}
    return {"name": f"nb_{p}", "field": C(e, p), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": e, "Type": 0}],
                       "Where": [{"Condition": {"Not": {"Expression": {"In": {"Expressions": [c], "Values": [[{"Literal": {"Value": "null"}}]]}}}}}]}}
def f_range(e, p, lo, hi):
    c = {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": p}}
    cmp = lambda k, v: {"Comparison": {"ComparisonKind": k, "Left": c, "Right": {"Literal": {"Value": f"{v}L"}}}}
    return {"name": f"rg_{p}", "field": C(e, p), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": e, "Type": 0}],
                       "Where": [{"Condition": {"And": {"Left": cmp(2, lo), "Right": cmp(4, hi)}}}]}}
def no_total(v):
    v["visual"]["objects"] = {"total": [{"properties": {"totals": {"expr": {"Literal": {"Value": "false"}}}}}]}; return v
def f_in(e, p, values):
    c = {"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": p}}
    return {"name": f"in_{p}", "field": C(e, p), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": e, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [c], "Values": [[{"Literal": {"Value": "'" + v + "'"}}] for v in values]}}}]}}
def with_filters(v, *fs):
    v["filterConfig"] = {"filters": list(fs)}; return v

MORPHL = ["形態素解析（現代書き言葉UniDic）"]
AUTHORS = ["夏目漱石", "森鴎外", "芥川竜之介", "太宰治", "宮沢賢治", "北原白秋", "正岡子規", "島崎藤村", "永井荷風", "小川未明", "吉川英治", "泉鏡花"]
if mode == "rpt":
    smid = sys.argv[2]
    form, season, decade, word = C("m_form", "form"), C("m_season", "season"), C("m_works", "born_decade"), C("m_hits", "word")
    rate, share, cnt, works, chars = M("m_hits", "千字あたり季節語"), M("m_hits", "季節語の割合"), M("m_hits", "季節語数"), M("m_works", "作品数"), M("m_works", "総字数")
    pages = {
      "season_form": ("季節×形式", [
        visual("rate_chart", "clusteredColumnChart", 20, 20, 760, 420, {"Category": [form], "Series": [season], "Y": [rate]}, "形式ごとの季節語（本文1,000字あたり）"),
        visual("form_table", "tableEx", 800, 20, 460, 200, {"Values": [form, works, chars, M("m_hits", "季節語のある作品の割合")]}, "形式ごとの作品数と字数"),
        visual("matrix", "pivotTable", 800, 240, 460, 200, {"Rows": [form], "Columns": [season], "Values": [cnt]}, "季節語の出現数"),
        visual("share_chart", "hundredPercentStackedBarChart", 20, 460, 1240, 240, {"Category": [form], "Series": [season], "Y": [cnt]}, "季節語の内訳（形式ごとに100%）")]),
      "decade": ("作者の生年代", [
        with_filters(visual("form_slicer", "slicer", 20, 20, 200, 200, {"Values": [form]}, "形式"), f_notblank("m_form", "form")),
        with_filters(visual("decade_share", "lineChart", 240, 20, 1020, 420, {"Category": [decade], "Series": [season], "Y": [share]}, "作者の生年代ごとの季節語の内訳（作品20件以上の1860〜1910年代）"), f_range("m_works", "born_decade", 1860, 1910)),
        with_filters(visual("decade_works", "clusteredColumnChart", 240, 460, 1020, 240, {"Category": [decade], "Y": [works]}, "生年代ごとの作品数（生年不明を除く）"), f_notblank("m_works", "born_decade"))]),
      "methods": ("数え方の比較", [
        with_filters(visual("method_form_slicer", "slicer", 20, 20, 200, 200, {"Values": [form]}, "形式"), f_notblank("m_form", "form")),
        visual("method_share", "clusteredColumnChart", 240, 20, 1020, 420, {"Category": [season], "Series": [C("m_method", "method")], "Y": [M("m_hits_methods", "季節語の割合（数え方別）")]}, "数え方ごとの季節語の内訳"),
        no_total(visual("method_total", "tableEx", 240, 460, 1020, 240, {"Values": [C("m_method", "method"), M("m_hits_methods", "季節語数（数え方別）")]}, "数え方ごとの季節語の合計"))]),
      "all_genre": ("全作品: ジャンル×季節", [
        with_filters(visual("ag_share", "hundredPercentStackedBarChart", 20, 20, 1240, 420, {"Category": [C("m_genre", "genre")], "Series": [season], "Y": [M("m_hits_all", "季節語数（全作品）")]}, "ジャンルごとの季節語の内訳（12,973作品、形態素解析）"), f_in("m_method", "method", MORPHL), f_notblank("m_genre", "genre")),
        with_filters(no_total(visual("ag_table", "tableEx", 20, 460, 1240, 240, {"Values": [C("m_genre", "genre"), M("m_works_all", "作品数（全作品）"), M("m_works_all", "総字数（全作品）"), M("m_hits_all", "季節語数（全作品）"), M("m_hits_all", "千字あたり季節語（全作品）")]}, "ジャンルごとの作品数・字数・季節語")), f_in("m_method", "method", MORPHL), f_notblank("m_genre", "genre"))]),
      "all_author": ("全作品: 作家", [
        with_filters(visual("au_share", "hundredPercentStackedBarChart", 20, 20, 1240, 680, {"Category": [C("m_works_all", "author")], "Series": [season], "Y": [M("m_hits_all", "季節語数（全作品）")]}, "作家ごとの季節語の内訳（形態素解析）"), f_in("m_method", "method", MORPHL), f_in("m_works_all", "author", AUTHORS))]),
      "all_emotion": ("全作品: 心情語", [
        with_filters(visual("em_matrix", "pivotTable", 20, 20, 820, 400, {"Rows": [C("m_genre", "genre")], "Columns": [season], "Values": [M("m_emotion_all", "心情語の率（季節語の3行）")]}, "季節語の行と前後1行に心情語が出る割合"), f_notblank("m_genre", "genre"), f_notblank("m_season", "season")),
        with_filters(no_total(visual("em_base", "tableEx", 860, 20, 400, 400, {"Values": [C("m_genre", "genre"), M("m_emotion_base_all", "心情語の率（全行の3行・基準）")]}, "基準: 全行の3行の窓")), f_notblank("m_genre", "genre"))]),
      "words": ("よく出る季節語", [
        with_filters(visual("word_slicer", "slicer", 20, 20, 200, 200, {"Values": [form]}, "形式"), f_notblank("m_form", "form")),
        with_filters(visual("season_slicer", "slicer", 20, 240, 200, 200, {"Values": [season]}, "季節"), f_notblank("m_season", "season")),
        visual("word_bar", "barChart", 240, 20, 1020, 680, {"Category": [word], "Y": [cnt]}, "季節語の出現数", sort=cnt)])}
    parts = []
    def add(path, obj): parts.append({"path": path, "payload": b64(obj), "payloadType": "InlineBase64"})
    add("definition.pbir", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json", "version": "4.0",
                            "datasetReference": {"byConnection": {"connectionString": f"semanticmodelid={smid}"}}})
    add("definition/version.json", {"$schema": f"{S}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    add("definition/report.json", {"$schema": f"{S}/report/1.0.0/schema.json", "layoutOptimization": "None",
        "themeCollection": {"baseTheme": {"name": "CY24SU06", "reportVersionAtImport": "5.55", "type": "SharedResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [{"name": "CY24SU06", "path": "BaseThemes/CY24SU06.json", "type": "BaseTheme"}]}]})
    add("definition/pages/pages.json", {"$schema": f"{S}/pagesMetadata/1.0.0/schema.json", "pageOrder": list(pages), "activePageName": "season_form"})
    for pid, (disp, vis) in pages.items():
        add(f"definition/pages/{pid}/page.json", {"$schema": f"{S}/page/2.0.0/schema.json", "name": pid, "displayName": disp, "displayOption": "FitToPage", "height": 720, "width": 1280})
        for v in vis: add(f"definition/pages/{pid}/visuals/{v['name']}/visual.json", v)
    json.dump({"displayName": "rpt_aozora_seasons", "description": "青空文庫の詩歌と季節の言葉", "definition": {"parts": parts}}, open("rptbody.json", "w"))
print("built", mode)
