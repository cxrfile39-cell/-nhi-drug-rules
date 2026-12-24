"""PDF -> 文字：依版面座標把折行還原成段落，表格一列一行（儲存格以｜分隔）。"""
import re, sys

MARK = re.compile(r"""^(?:
    \d{1,2}(?:\s?\.\s?\d{1,3})+\s?\.(?!\d) | \d{1,2}(?:\.\d{1,3}){2,}\s?(?=[A-Za-z\u4e00-\u9fff]) | \d{1,2}\s?[.．、](?!\d) | \d{1,2}\s?[)）] |
    [(（]\s?(?:\d{1,2}|[一二三四五六七八九十]{1,3}|[a-zA-Z]|[ivx]{1,4})\s?[)）] |
    [一二三四五六七八九十]{1,3}\s?、 | [\u2160-\u217f\u2460-\u249b]+ |
    (?:[IVX]{1,4}|[ivx]{1,4}|[A-Ha-h])[.、]\s? | [●◎○•※＊*■□◆▪☆★\uf000-\uf0ff] | 註\s?\d*\s?[：:.、] | 備註 | 附表 | 第\s?\d+\s?節\s
)""", re.X)
FOOT = re.compile(r"^(第\s*\d+\s*節\s*[-–]\s*)?\d+$")
opened = lambda s: s.count("(") + s.count("（") > s.count(")") + s.count("）")


def glue(a, b):
    return a + (" " if re.search(r"[A-Za-z0-9,;:%)]$", a) and re.match(r"[A-Za-z0-9(]", b) else "") + b


def extract(path, pages=None):
    """pages 若給 list，會填入每一段起始的 PDF 頁碼。"""
    import pdfplumber
    items = []                                              # (文字, 左, 右, 是否表格)
    with pdfplumber.open(path) as pdf:
        for no, pg in enumerate(pdf.pages, 1):
            tables = [t for t in pg.find_tables() if len(t.rows) > 1 and max(len(r.cells) for r in t.rows) > 1]
            rows = []
            for t in tables:
                b = t.bbox
                for r, cells in zip(t.rows, t.extract()):
                    c = [re.sub(r"\s*\n\s*", " ", x or "").strip() for x in cells]
                    if any(c): rows.append((r.bbox[1], "｜".join(x for x in c if x), 0, 0, True))
                pg = pg.filter(lambda o, b=b: not (o.get("object_type") == "char" and
                               b[0] - 1 <= (o["x0"] + o["x1"]) / 2 <= b[2] + 1 and b[1] - 1 <= (o["top"] + o["bottom"]) / 2 <= b[3] + 1))
            for l in pg.extract_text_lines(x_tolerance=2, y_tolerance=4):
                rows.append((l["top"], l["text"].strip(), l["x0"], l["x1"], False))
            for top, s, x0, x1, tb in sorted(rows, key=lambda r: r[0]):
                if s and not FOOT.match(s): items.append((s, x0, x1, tb, no))
    if not items: return ""
    xs = sorted(x1 for _, _, x1, tb, _ in items if not tb)
    right = xs[int(len(xs) * .97)] if xs else 0
    out, prev, pages = [], None, [] if pages is None else pages
    for s, x0, x1, tb, no in items:
        join = (prev and not tb and not prev[1] and not MARK.match(s) and len(out[-1]) < 3000
                and (prev[0] > right - 62 or (opened(out[-1][-200:]) and x0 > 90)))
        if join: out[-1] = glue(out[-1], s)
        else: out.append(s); pages.append(no)
        prev = (x1, tb)
    return "\n".join(out)


if __name__ == "__main__": print(extract(sys.argv[1]))
