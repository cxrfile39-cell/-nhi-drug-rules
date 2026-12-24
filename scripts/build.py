#!/usr/bin/env python3
"""健保藥品給付規定：解析官方檔案 -> 條文 JSON、生效日變動、版本差異。僅用標準函式庫 + LibreOffice。

輸入  inbox/ 內手動上傳的 .odt/.doc/.docx；source/index.json 是每日查核的更新日與連結（不含檔案）
輸出  site/data/*.json；轉出的純文字存 data/text/NN.txt（也方便在 GitHub 直接看 diff）
"""
import datetime as dt, difflib, hashlib, json, re, shutil, subprocess, sys, tempfile, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from specialties import ORDER, DEFAULT, BY_NUMBER, ALWAYS, KEYWORDS

SRC, INBOX, TEXT, OUT = ROOT / "source", ROOT / "inbox", ROOT / "data/text", ROOT / "site/data"
NAMES = ["通則", "神經系統藥物", "心臟血管及腎臟藥物", "代謝及營養劑", "血液治療藥物", "激素及影響內分泌機轉藥物",
         "呼吸道藥物", "腸胃藥物", "免疫製劑", "抗癌瘤藥物", "抗微生物劑", "解毒劑", "耳鼻喉科製劑", "皮膚科製劑",
         "眼科製劑", "婦科製劑"]
PAGE = "https://www.nhi.gov.tw/ch/cp-7593-ad2a9-3397-1.html"
CN = {c: i for i, c in enumerate("〇一二三四五六七八九十")}
TPE = dt.timezone(dt.timedelta(hours=8))
DATE = re.compile(r"(?<!\d)(\d{2,3})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})(?!\d)")
DATE_GROUP = re.compile(r"[(（]\s*\d{2,3}\s*/\s*\d{1,2}\s*/\s*\d{1,2}[^()（）]*[)）]")


def cn2int(s):
    if s in CN: return CN[s]
    if s.startswith("十"): return 10 + CN[s[1]]
    raise ValueError(s)


def load(p, default):
    return json.loads(p.read_text("utf-8")) if p.exists() else default


def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")


# ---------- 檔案 -> 文字 ----------
def to_text(path):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["soffice", f"-env:UserInstallation=file://{d}/profile", "--headless", "--convert-to",
                        "txt:Text (encoded):UTF8", "--outdir", d, str(path)],
                       check=True, capture_output=True, timeout=300)
        out = Path(d) / (path.stem + ".txt")
        if not out.exists(): raise RuntimeError(f"無法轉換 {path.name}")
        return clean(out.read_text("utf-8-sig"))


def clean(t):
    lines = []
    for ln in t.replace("\r", "").replace("\f", "\n").split("\n"):
        ln = re.sub(r"[ \t\u00a0\u3000]+", " ", ln).strip()
        if ln: lines.append(ln)
    return "\n".join(lines)


def which_chapter(text):
    """由內容辨識章節，所以手動上傳的檔名叫什麼都可以。"""
    head = text[:300]
    m = re.search(r"第\s*(十[一二三四五]?|[一二三四五六七八九]|\d{1,2})\s*節", head)
    if m: return int(m[1]) if m[1].isdigit() else cn2int(m[1])
    if "通則" in head: return 0
    m = re.search(r"^(\d{1,2})\.1\.?\s*\D", text, re.M)
    if m and 1 <= int(m[1]) <= 15: return int(m[1])
    raise ValueError("看不出是第幾節")


# ---------- 文字 -> 條文 ----------
def is_date(m):
    y, mo, d = map(int, m.groups())
    return (80 <= y <= dt.date.today().year - 1911 + 3) and 1 <= mo <= 12 and 1 <= d <= 31


def dates(s):
    return sorted({"%03d/%02d/%02d" % tuple(map(int, m.groups())) for m in DATE.finditer(s) if is_date(m)})


def heading(line, ch, last):
    if ch == 0:
        m = re.match(r"(十?[一二三四五六七八九十])\s*、", line)
        if not m: return None
        n = (cn2int(m[1]),)
        return n if n[0] == (last[0] if last else 0) + 1 else None
    m = re.match(rf"({ch}(?:\s?\.\s?\d{{1,3}})+)(\.|(?=[^\d.]))\s*(.*)", line)
    if not m: return None
    if not m[2] and re.match(r"(mg|ml|mL|g|kg|mcg|μg|µg|IU|cm|mm|%|％|倍|公|毫|週|個|年|歲|天|日|次|分|~|～|-|–|/|、)", m[3]): return None
    n = tuple(int(x) for x in re.sub(r"\s", "", m[1]).split("."))
    if last and n <= last: return None                       # 條號必須遞增，排除內文中的引用
    base = last or (ch, 0)
    i = next((k for k in range(max(len(n), len(base))) if k >= len(base) or k >= len(n) or n[k] != base[k]), 0)
    jump = n[i] - (base[i] if i < len(base) else 0) if i < len(n) else 0
    # 有句點的條號容許跳號（條文可能整段刪除）；沒句點的較可能是內文數字，從嚴
    if jump > (60 if m[2] else 2): return None
    return n


def parse(text, ch):
    rules, last, intro = [], None, []
    for line in filter(None, text.split("\n")):
        if re.fullmatch(r"(第\s*\d+\s*節\s*[-–]\s*)?\d+", line): continue     # 頁碼
        n = heading(line, ch, last)
        if n:
            last = n
            rules.append({"id": (f"0.{n[0]}" if ch == 0 else ".".join(map(str, n))), "lines": [line]})
        elif rules: rules[-1]["lines"].append(line)
        else: intro.append(line)
    out = []
    for r in rules:
        lines = r["lines"]
        # 標題的日期清單可能折到下一段：括號未閉合就併回來
        while len(lines) > 1 and unbalanced(lines[0]) and len(lines[0]) < 1500: lines[:2] = [lines[0] + lines[1]]
        # 下一行整行都是日期也屬於標題
        if len(lines) > 1 and re.fullmatch(DATE_GROUP.pattern + r"[：:。]?", lines[1]): lines[:2] = [lines[0] + lines[1]]
        h = lines[0]
        title = DATE_GROUP.sub("", h)
        if ch: title = re.sub(r"^[\d.\s]+", "", title)
        else: title = re.sub(r"^[一二三四五六七八九十]+\s*、\s*", "", title)
        title = title.strip(" ：:。") or h
        out.append({"id": r["id"], "title": title, "head": h, "lines": lines[1:],
                    "dates": dates(h), "latest": max(dates("\n".join(lines)), default="")})
    return {"intro": intro, "rules": out}


def unbalanced(s):
    return s.count("(") + s.count("（") > s.count(")") + s.count("）")


# ---------- 分科 ----------
def specialties(ch, rule, focus):
    found = set()
    for pre in sorted(BY_NUMBER, key=len, reverse=True):
        if rule["id"] == pre or rule["id"].startswith(pre + "."):
            found |= set(BY_NUMBER[pre]); break
    if ch in ALWAYS: found |= set(DEFAULT[ch])
    if ch == 0: return ["通則／全科"]
    def scan(t):
        t = unicodedata.normalize("NFKC", t)
        return {s for s, k in KEYWORDS.items() if re.search(k, t)}
    hits = scan(rule["title"] + "\n" + focus)
    if not hits and not found: hits = scan("\n".join(rule["lines"]))
    found |= hits
    return [s for s in ORDER if s in (found or set(DEFAULT[ch]))]


# ---------- 依官方條文內標註的生效日，整理變動 ----------
def dated_changes(ch, parsed, since):
    out = []
    for r in parsed["rules"]:
        for d in dates("\n".join([r["head"]] + r["lines"])):
            if d < since: continue
            marked = [l for l in r["lines"] if d in dates(l)]
            deleted = [l for l in marked if re.search(r"[(（]?刪除[)）]?", l)]
            every = dates("\n".join([r["head"]] + r["lines"]))
            if re.search(r"[(（]\s*刪除\s*[)）]", DATE_GROUP.sub("", r["head"])) and d == r["latest"]: kind = "刪除"
            elif r["dates"] == [d] and every[0] == d: kind = "新增"
            else: kind = "修訂"
            if kind == "新增": ex = r["lines"][:12]
            else: ex = marked[:12]
            focus = "\n".join(r["lines"] if kind == "新增" else marked)
            out.append({"date": d, "ch": ch, "id": r["id"], "title": r["title"], "kind": kind, "excerpt": ex,
                        "more": max(0, (len(r["lines"]) if kind == "新增" else len(marked)) - 12),
                        "partDeleted": bool(deleted) and kind == "修訂", "spec": specialties(ch, r, focus)})
    return out


# ---------- 前後版本逐字比對 ----------
def ops(a, b):
    tok = lambda s: re.findall(r"[A-Za-z0-9.]+|\s+|.", s, re.S)
    A, B, res = tok(a), tok(b), []
    for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if t == "equal": res.append(["=", "".join(A[i1:i2])])
        else:
            if i2 > i1: res.append(["-", "".join(A[i1:i2])])
            if j2 > j1: res.append(["+", "".join(B[j1:j2])])
    return res


def line_diff(old, new):
    res = []
    for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if t == "equal": continue
        a, b = old[i1:i2], new[j1:j2]
        if len(a) == len(b): res += [ops(x, y) for x, y in zip(a, b)]
        else: res += [[["-", x]] for x in a] + [[["+", x]] for x in b]
    return res


def version_diff(ch, old, new, when, updated):
    O, N, out = {r["id"]: r for r in old["rules"]}, {r["id"]: r for r in new["rules"]}, []
    full = lambda r: [r["head"]] + r["lines"]
    norm = lambda r: re.sub(r"\s", "", "".join(full(r)))
    for k in list(N) + [k for k in O if k not in N]:
        o, n = O.get(k), N.get(k)
        if o and n and norm(o) == norm(n): continue
        d = line_diff(full(o) if o else [], full(n) if n else [])
        focus = "\n".join(x[1] for l in d for x in l)
        out.append({"detected": when, "updated": updated, "ch": ch, "id": k, "title": (n or o)["title"],
                    "kind": "修訂" if o and n else "新增" if n else "刪除", "diff": d, "spec": specialties(ch, n or o, focus)})
    return out


# ---------- 主流程 ----------
def main():
    now = dt.datetime.now(TPE)
    index = load(SRC / "index.json", {"files": []})
    state = load(ROOT / "data/state.json", {"hash": {}, "updated": {}, "links": {}, "imported": {}})
    errors, notes = [], []
    listed = {f["chapter"]: f for f in index["files"]}
    jobs = sorted(p for p in INBOX.glob("*") if p.suffix.lower() in (".odt", ".doc", ".docx"))

    if "--need" in sys.argv:                                  # 給 workflow 判斷要不要安裝 LibreOffice
        print("yes" if jobs else "no")
        return

    history, chapters, fresh = load(OUT / "history.json", []), {}, []
    for p in jobs:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        try:
            text = to_text(p)
            ch = which_chapter(text)
            new = parse(text, ch)
            tp = TEXT / f"{ch:02d}.txt"
            old = parse(tp.read_text("utf-8"), ch) if tp.exists() else None
            if not new["rules"]: raise ValueError("沒有解析出任何條文")
            if old and len(new["rules"]) < len(old["rules"]) * .6: raise ValueError("條文數驟減，疑似檔案不完整，保留舊版")
        except Exception as e:
            errors.append(f"{p.name}：{e}"); print("ERROR", errors[-1]); continue
        if state["hash"].get(str(ch)) == h: notes.append(f"{'第 %d 節' % ch if ch else '通則'}上傳的檔案和上次完全相同，請確認下載到的是新版")
        state["updated"][str(ch)] = listed.get(ch, {}).get("updated", "")      # 視為健保署目前公布的版本
        state["links"][str(ch)] = listed.get(ch, {}).get("url", "")
        if old: fresh += version_diff(ch, old, new, now.strftime("%Y-%m-%d"), state["updated"].get(str(ch), ""))
        tp.parent.mkdir(parents=True, exist_ok=True); tp.write_text(text + "\n", "utf-8")
        state["hash"][str(ch)] = h
        state["imported"][str(ch)] = now.isoformat(timespec="minutes")
        p.unlink()
        print(f"第 {ch} 節：{len(new['rules'])} 條")

    since = "%03d/01/01" % (now.year - 1911 - 2)              # 近兩年多的生效日
    changes, meta = [], []
    for ch in range(16):
        tp = TEXT / f"{ch:02d}.txt"
        if not tp.exists(): continue
        parsed = parse(tp.read_text("utf-8"), ch)
        changes += dated_changes(ch, parsed, since)
        save(OUT / f"ch{ch:02d}.json", parsed)
        meta.append({"ch": ch, "name": NAMES[ch], "rules": len(parsed["rules"]), "updated": state["updated"].get(str(ch), ""),
                     "url": state["links"].get(str(ch), ""), "imported": state["imported"].get(str(ch), "")})
    pending = [{"ch": c, "name": NAMES[c], "updated": f["updated"], "url": f["url"], "have": state["updated"].get(str(c), ""),
                "isNew": str(c) not in state["imported"]} for c, f in sorted(listed.items())
               if str(c) not in state["imported"] or (state["updated"].get(str(c), ""), state["links"].get(str(c), "")) != (f["updated"], f["url"])]
    changes.sort(key=lambda c: (c["ch"], [int(x) for x in c["id"].split(".")]))
    changes.sort(key=lambda c: c["date"], reverse=True)
    history = (fresh + history)[:1500]
    save(OUT / "changes.json", changes); save(OUT / "history.json", history)
    times = [t for t in [index.get("checkedAt", "")] + list(state["imported"].values()) if t]
    save(OUT / "meta.json", {"page": PAGE, "checkedAt": index.get("checkedAt", ""), "builtAt": now.isoformat(timespec="minutes"),
                             "dataAt": max(times, default=""), "specialties": ORDER, "chapters": meta, "pending": pending, "errors": errors, "notes": notes})
    save(ROOT / "data/state.json", state)
    print(f"{len(meta)} 章、{len(changes)} 筆生效日變動、本次版本差異 {len(fresh)} 筆、錯誤 {len(errors)}")


if __name__ == "__main__": main()
