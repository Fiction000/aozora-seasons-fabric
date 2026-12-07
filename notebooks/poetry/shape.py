import re, statistics

RUBY = re.compile(r"《[^》]*》")
NOTE = re.compile(r"［＃[^］]*］")
SEP = re.compile(r"^-{20,}$", re.M)


def clean(text: str) -> str:
    """青空文庫のテキストから見出し・注記・ルビ・奥付を外して本文だけにする。"""
    t = text.replace("\r\n", "\n")
    parts = SEP.split(t)
    if len(parts) >= 3:          # 記号説明ブロックがある場合はその後ろが本文
        t = "-".join(parts[2:]) if False else parts[2]
    else:                        # ない場合はタイトル・著者の2行を飛ばす
        t = "\n".join(t.split("\n")[2:])
    t = re.split(r"\n\s*底本[：:]", t)[0]
    t = RUBY.sub("", t)
    t = NOTE.sub("", t)
    t = t.replace("｜", "").replace("※", "")
    return t.strip()


def features(body: str) -> dict:
    lines = [l.strip().replace("\u3000", "") for l in body.split("\n")]
    lines = [l for l in lines if l]
    if not lines:
        return {"n_lines": 0, "median_len": 0, "period_ratio": 0.0, "long_ratio": 0.0, "chars": 0}
    lens = [len(l) for l in lines]
    return {
        "n_lines": len(lines),
        "median_len": statistics.median(lens),
        "period_ratio": sum("。" in l for l in lines) / len(lines),
        "long_ratio": sum(n > 45 for n in lens) / len(lines),
        "chars": sum(lens),
        "len_14_20": sum(14 <= n <= 20 for n in lens) / len(lines),
        "len_26_40": sum(26 <= n <= 40 for n in lens) / len(lines),
    }


HAIKU_T = re.compile(r"(句集|俳句|発句|句帖|句稿|句抄|川柳|連句|句$)")
TANKA_T = re.compile(r"(歌集|短歌|和歌|百首|首$|歌抄|歌稿)")
CRIT_T = re.compile(r"(論|について|を読む|に与ふ|序$|」序|序文|あとがき|後記|解題|鑑賞)")
DIARY_T = re.compile(r"(日記|記$|日誌)")


def classify(f: dict, title: str = "", src: str = "") -> str:
    """本文の形（行の長さ・句点の割合）と題名で、詩／短歌・和歌／俳句／評論を分ける。"""
    if f["n_lines"] == 0:
        return "不明"
    if DIARY_T.search(title):
        return "日記・随筆"
    if CRIT_T.search(title) or f["long_ratio"] >= 0.3 or (f["period_ratio"] >= 0.5 and f["median_len"] >= 25):
        return "評論"
    meta = f"{title} {src}"
    if HAIKU_T.search(meta) and f["median_len"] <= 22:
        return "俳句"
    if TANKA_T.search(meta) and f["median_len"] <= 40:
        return "短歌・和歌"
    if f["len_26_40"] >= 0.6 and f["n_lines"] >= 10 and f["period_ratio"] < 0.1:
        return "短歌・和歌"
    return "詩"
