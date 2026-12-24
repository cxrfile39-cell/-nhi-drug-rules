#!/usr/bin/env python3
"""健保藥品給付規定：解析官方檔案 -> 條文 JSON、生效日變動、版本差異。僅用標準函式庫 + LibreOffice。

輸入  inbox/ 內手動上傳的 .pdf/.odt/.doc/.docx；source/index.json 是每日查核的更新日與連結（不含檔案）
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
def to_text(path, strict=True, pages=None):
    if path.suffix.lower() == ".pdf":
        from pdftext import extract
        t = clean(extract(path, pages))
        if pages and len(pages) != t.count("\n") + 1: pages.clear()       # 對不上就不提供頁碼，不猜
        if strict and len(t) < 100: raise ValueError("PDF 沒有文字（可能是掃描檔），請改用 ODT")
        return t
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
    m = re.match(rf"({ch}(?:\s?\.\d{{1,3}})+)(\s?\.|(?=[^\d.]))\s*(.*)", line)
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


def parse(text, ch, pages=None):
    rules, last, intro = [], None, []
    rows = [x for x in text.split("\n") if x]
    pages = pages if pages and len(pages) == len(rows) else [0] * len(rows)
    for line, pg in zip(rows, pages):
        if re.fullmatch(r"(第\s*\d+\s*節\s*[-–]\s*)?\d+", line): continue     # 頁碼
        n = heading(line, ch, last)
        if n:
            last = n
            rules.append({"id": (f"0.{n[0]}" if ch == 0 else ".".join(map(str, n))), "lines": [line], "pg": [pg]})
        elif rules and re.fullmatch(DATE_GROUP.pattern + r"[：:。]?", line): rules[-1]["lines"][-1] += line   # 折行後單獨成行的日期
        elif rules: rules[-1]["lines"].append(line); rules[-1]["pg"].append(pg)
        else: intro.append(line)
    out = []
    for r in rules:
        lines = r["lines"]
        # 標題的日期清單可能折到下一段：括號未閉合就併回來
        while len(lines) > 1 and unbalanced(lines[0]) and len(lines[0]) < 1500:
            lines[:2] = [lines[0] + lines[1]]; del r["pg"][1]
        # 下一行整行都是日期也屬於標題
        if len(lines) > 1 and re.fullmatch(DATE_GROUP.pattern + r"[：:。]?", lines[1]):
            lines[:2] = [lines[0] + lines[1]]; del r["pg"][1]
        h = lines[0]
        title = DATE_GROUP.sub("", h)
        if ch: title = re.sub(r"^[\d.\s]+", "", title)
        else: title = re.sub(r"^[一二三四五六七八九十]+\s*、\s*", "", title)
        title = title.strip(" ：:。") or h
        out.append({"id": r["id"], "title": title, "head": h, "lines": lines[1:], "pg": r["pg"] if r["pg"][0] else [],
                    "dates": dates(h), "latest": max(dates("\n".join(lines)), default="")})
    return {"intro": intro, "rules": out}


def unbalanced(s):
    return s.count("(") + s.count("（") > s.count(")") + s.count("）")


# ---------- 分科 ----------
SKIP = re.compile(r"排除|禁忌|不得|不宜|不應|懷孕|授乳|篩檢|停止使用|停用|停止治療|感染症|活動性感染|不含|不包括")

def specialties(ch, rule, focus):
    found = set()
    for pre in sorted(BY_NUMBER, key=len, reverse=True):
        if rule["id"] == pre or rule["id"].startswith(pre + "."):
            found |= set(BY_NUMBER[pre]); break
    if ch in ALWAYS: found |= set(DEFAULT[ch])
    if ch == 0: return ["通則／全科"]
    def scan(lines):
        # 排除條件、禁忌、篩檢提醒會提到其他科的病名，不列入判斷
        t = tidy("\n".join(l for l in lines if not SKIP.search(l)))
        return {s for s, k in KEYWORDS.items() if re.search(k, t)}
    hits = scan([rule["title"]] + focus.split("\n"))
    if not hits: hits = scan(rule["lines"][:5])
    if not hits and not found: hits = scan(rule["lines"])
    found |= hits
    return [s for s in ORDER if s in (found or set(DEFAULT[ch]))]


# ---------- 依官方條文內標註的生效日，整理變動 ----------
STYLES = [r"\d{1,2}\s?[.．、](?!\d)", r"[(（]\s?\d{1,2}\s?[)）]", r"\d{1,2}\s?[)）]", r"[\u2160-\u216f]|(?:IX|IV|V?I{1,3}|V|X)[.、]", r"[\u2170-\u217f]|(?:ix|iv|v?i{1,3}|v|x)[.、]",
          r"[A-H][.、]", r"[a-h][.、]", r"[(（][a-zA-Z][)）]", r"[\u2460-\u2473]", r"[一二三四五六七八九十]{1,3}\s?、", r"[(（][一二三四五六七八九十]{1,3}[)）]", r"[●◎○•※＊*■◆▪]"]


def parents(lines):
    """每一段所屬的上層條目（例：Ⅱ 屬於 (1)，(1) 屬於 2.）。依編號樣式推定。"""
    stack, out = [], []
    for i, l in enumerate(lines):
        st = next((k for k, p in enumerate(STYLES) if re.match(p, l)), None)
        if st is None: out.append([j for _, j in stack]); continue
        while any(k == st for k, _ in stack): stack.pop()
        out.append([j for _, j in stack]); stack.append((st, i))
    return out


def dated_changes(ch, parsed, since):
    out = []
    for r in parsed["rules"]:
        tree = parents(r["lines"])
        for d in dates("\n".join([r["head"]] + r["lines"])):
            if d < since: continue
            at = [i for i, l in enumerate(r["lines"]) if d in dates(l)]
            marked = [r["lines"][i] for i in at]
            deleted = [l for l in marked if re.search(r"[(（]?刪除[)）]?", l)]
            every = dates("\n".join([r["head"]] + r["lines"]))
            if re.search(r"[(（]\s*刪除\s*[)）]|^刪除", DATE_GROUP.sub("", r["head"]) + "\n" + r["title"], re.M) and d == r["latest"]: kind = "刪除"
            elif r["dates"] == [d] and every[0] == d: kind = "新增"
            else: kind = "修訂"
            if kind == "新增": ex = r["lines"][:12]
            else: ex = marked[:12]
            focus = "\n".join(r["lines"][:3] if kind == "新增" else marked)
            up = sorted({j for i in at for j in tree[i]} - set(at))
            page = (r["pg"][at[0] + 1] if at and kind == "修訂" else r["pg"][0]) if r["pg"] else 0
            out.append({"at": at, "up": up, "page": page, "date": d, "ch": ch, "id": r["id"], "title": r["title"], "kind": kind, "excerpt": ex,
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


def tidy(s):
    """去掉中文前後的空白，避免 PDF 與 ODT 的排版差異被當成修訂。"""
    return re.sub(r"\s+(?=[^\w]|[\u2e80-\uffff])|(?<=[\u2e80-\uffff])\s+", "", s)


def line_diff(old, new):
    old, new, res = [tidy(x) for x in old], [tidy(x) for x in new], []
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


# ---------- 附表（不解析內容，只建立目錄與下載） ----------
def add_appendix(p, text, items):
    pat = r"附表\s*([一二三四五六七八九十]+)(?:\s*-\s*([A-Z])(?![a-z])|之([一二三四五六七八九十]+))?"
    dst_dir = ROOT / "site/appendix"; dst_dir.mkdir(exist_ok=True)
    d = re.search(r"_(\d{3})(\d{2})(\d{2})(?=\D|$)", p.name)
    date = "/".join(d.groups()) if d else ""
    def put(key, label, title):
        dst = dst_dir / (key + p.suffix.lower()); shutil.copyfile(p, dst)
        a = {"id": key, "label": label, "title": title, "date": date, "file": dst.name}
        k = lambda x: [int(x["id"].split("-")[0]), x["id"].partition("-")[2].zfill(3)]
        items[:] = sorted([x for x in items if x["id"] != key] + [a], key=k)
        return a
    if "事前審查申請表" in p.name and "附表" not in p.name: return put("0", "通用", "藥品事前審查申請表（空白表格）")
    if "使用說明" in p.name: return put("13-0", "附表十三、十五", "數位 PDF 檔案使用說明")
    m = re.search(pat, p.name) or re.search(pat, text[:300])                 # 檔名優先，內文可能引用其他附表
    if not m: raise ValueError("看不出是附表幾")
    big = lambda s: cn2int(s) if s in CN or s.startswith("十") else (CN[s[0]] * 10 + (CN[s[2]] if len(s) > 2 else 0))
    n, sub = big(m[1]), m[2] or (str(big(m[3])) if m[3] else "")
    key = f"{n}-{sub}" if sub else str(n)
    label = "附表" + m[1] + (f"-{m[2]}" if m[2] else f"之{m[3]}" if m[3] else "")
    body = re.sub(r"\s*\n\s*", " ", text[:500])
    at = next((x for x in re.finditer(pat, body) if x.groups() == m.groups()), None)
    t = re.split(r"\s*(?:｜|醫院代號|姓名|衛生福利部中央健康保險署（|第八凝血|Check if|勾選|疾病特性|分區別|一、|修訂日期|申請類別|\d{3}\s?年\s?\d+\s?月|病人本人|異位性皮膚炎面積（|[(（]第一頁)", body[at.end():])[0] if at else ""
    t = t.strip(" ：:-。")
    t = re.sub(r"(.)\1{3}", r"\1", t)
    end = re.search(r".*?(?:申請表|申報表|評估表|紀錄表|積分表|品名表|評量表|劑量表|查檢表|檢查表|一覽表|同意書|協議書|申請書|計算圖|醫治病症|副作用|的定義|】|index）)」?(?:\s?[(（](?!\d)[^()（）]*(?:[(（][^()（）]*[)）][^()（）]*)*[)）])?", t)
    t = (end[0] if end else t).replace(" DESCRIPTION", "")
    if len(t) < 6 or (not end and len(t) > 60):                                                           # 內文讀不到標題就用檔名
        t = re.sub(r"[_\s]+", " ", re.sub(pat, "", re.sub(r"^che?a?p\d+_", "", p.stem))).strip(" -") or label
    return put(key, label, t)


# ---------- 主流程 ----------
def main():
    now = dt.datetime.now(TPE)
    index = load(SRC / "index.json", {"files": []})
    state = load(ROOT / "data/state.json", {"hash": {}, "updated": {}, "links": {}, "imported": {}})
    errors, notes = [], []
    listed = {f["chapter"]: f for f in index["files"]}
    jobs = sorted(p for p in INBOX.glob("*") if p.suffix.lower() in (".odt", ".doc", ".docx", ".pdf"))

    if "--need" in sys.argv:                                  # 給 workflow 判斷要不要安裝 LibreOffice
        print("yes" if jobs else "no")
        return

    history, fresh, appendix = load(OUT / "history.json", []), [], load(OUT / "appendix.json", [])
    for p in jobs:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        try:
            aux = "附表" in p.name or "事前審查申請表" in p.name
            pages = []
            text = to_text(p, strict=not aux, pages=pages)
            if aux or "附表" in text[:40]:
                a = add_appendix(p, text, appendix); print("附表", a["id"], a["title"]); p.unlink(); continue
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
        save(TEXT / f"{ch:02d}.pages.json", pages)
        for x in (ROOT / "site/source").glob(f"{ch:02d}.*"): x.unlink()
        dst = ROOT / "site/source" / f"{ch:02d}{p.suffix.lower()}"; dst.parent.mkdir(exist_ok=True); shutil.copyfile(p, dst)
        state["hash"][str(ch)] = h
        state["imported"][str(ch)] = now.isoformat(timespec="minutes")
        p.unlink()
        print(f"第 {ch} 節：{len(new['rules'])} 條")

    since = "%03d/01/01" % (now.year - 1911 - 2)              # 近兩年多的生效日
    changes, meta = [], []
    for ch in range(16):
        tp = TEXT / f"{ch:02d}.txt"
        if not tp.exists(): continue
        parsed = parse(tp.read_text("utf-8"), ch, load(TEXT / f"{ch:02d}.pages.json", []))
        copy = next((ROOT / "site/source").glob(f"{ch:02d}.*"), None)
        changes += dated_changes(ch, parsed, since)
        save(OUT / f"ch{ch:02d}.json", parsed)
        meta.append({"ch": ch, "name": NAMES[ch], "rules": len(parsed["rules"]), "file": f"source/{copy.name}?v={state['hash'][str(ch)][:8]}" if copy else "", "updated": state["updated"].get(str(ch), ""),
                     "url": state["links"].get(str(ch), ""), "imported": state["imported"].get(str(ch), "")})
    pending = [{"ch": c, "name": NAMES[c], "updated": f["updated"], "url": f["url"], "have": state["updated"].get(str(c), ""),
                "isNew": str(c) not in state["imported"]} for c, f in sorted(listed.items())
               if str(c) not in state["imported"] or (state["updated"].get(str(c), ""), state["links"].get(str(c), "")) != (f["updated"], f["url"])]
    changes.sort(key=lambda c: (c["ch"], [int(x) for x in c["id"].split(".")]))
    changes.sort(key=lambda c: c["date"], reverse=True)
    history = (fresh + history)[:1500]
    save(OUT / "appendix.json", appendix); save(OUT / "changes.json", changes); save(OUT / "history.json", history)
    times = [t for t in [index.get("checkedAt", "")] + list(state["imported"].values()) if t]
    save(OUT / "meta.json", {"page": PAGE, "checkedAt": index.get("checkedAt", ""), "builtAt": now.isoformat(timespec="minutes"),
                             "dataAt": max(times, default=""), "specialties": ORDER, "chapters": meta, "pending": pending, "errors": errors, "notes": notes})
    save(ROOT / "data/state.json", state)
    print(f"{len(meta)} 章、{len(changes)} 筆生效日變動、本次版本差異 {len(fresh)} 筆、錯誤 {len(errors)}")


if __name__ == "__main__": main()
