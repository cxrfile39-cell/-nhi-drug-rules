#!/usr/bin/env python3
"""把「健保署頁面目前各章的更新日與 ODT 連結」寫進 source/index.json。只記錄清單，不下載檔案。

用法：python3 scripts/check.py list.json [--at 2026-12-24T10:17+08:00]
list.json：[{"chapter":0,"updated":"115.10.22","url":"/ch/dl-….odt"}, … 共 16 筆]；頁面沒寫更新日就填 ""
任何一筆不合理就整批拒絕，保留前一次的結果。
"""
import datetime as dt, json, re, sys
from pathlib import Path
F = Path(__file__).resolve().parent.parent / "source/index.json"
TPE = dt.timezone(dt.timedelta(hours=8))
now = dt.datetime.now(TPE)
at = dt.datetime.fromisoformat(sys.argv[sys.argv.index("--at") + 1].replace("Z", "+00:00")).astimezone(TPE) if "--at" in sys.argv else now
old = json.loads(F.read_text("utf-8")) if F.exists() else {"checkedAt": "", "files": []}
prev = {f["chapter"]: f for f in old["files"]}
rows, out = json.loads(Path(sys.argv[1]).read_text("utf-8")), []
if at > now + dt.timedelta(minutes=5): sys.exit("查核時間在未來")
if old["checkedAt"] and at < dt.datetime.fromisoformat(old["checkedAt"]): sys.exit("這份頁面比上次查核還舊，不更新")
if sorted(r["chapter"] for r in rows) != list(range(16)): sys.exit("必須剛好是第 0 到 15 章")
for r in sorted(rows, key=lambda r: r["chapter"]):
    c, u, link = r["chapter"], r["updated"].strip(), r["url"].replace("https://www.nhi.gov.tw", "")
    if u:
        m = re.fullmatch(r"(1\d\d)[./](\d{1,2})[./](\d{1,2})", u)
        if not m: sys.exit(f"第 {c} 章日期格式錯誤：{u}")
        y, mo, d = map(int, m.groups())
        try: day = dt.date(y + 1911, mo, d)
        except ValueError: sys.exit(f"第 {c} 章日期不存在：{u}")
        if day > now.date() + dt.timedelta(days=31): sys.exit(f"第 {c} 章日期在未來：{u}")
        u = f"{y:03d}/{mo:02d}/{d:02d}"
    if not re.fullmatch(r"/ch/dl-\d+-[0-9a-f]{32}-1\.odt", link): sys.exit(f"第 {c} 章連結格式錯誤：{link}")
    if c in prev and u < prev[c]["updated"]: sys.exit(f"第 {c} 章更新日倒退：{prev[c]['updated']} -> {u or '無'}")
    out.append({"chapter": c, "updated": u, "url": "https://www.nhi.gov.tw" + link})
diff = [f["chapter"] for f in out if prev.get(f["chapter"]) != f]
F.parent.mkdir(exist_ok=True)
F.write_text(json.dumps({"checkedAt": at.isoformat(timespec="minutes"), "files": out}, ensure_ascii=False, indent=1) + "\n", "utf-8")
print("有變動的章節：", diff or "無")
