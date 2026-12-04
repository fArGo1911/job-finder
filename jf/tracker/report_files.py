"""The look of a report file (S32): the Word, PDF and Excel report are made from ONE laid-out table, built here from the same rows as the pasted text (jf/tracker/reports.py).
build() gives the layout: a title block (name, who it is for, period, made when), a summary line, then one table per ticked part with fixed column widths that add up to the page, dates in
the profile language's date style, the link as short text with the address only as its target, and a footer sentence. write_docx() and write_xlsx() draw that layout; the PDF is the Word
file turned into a PDF by the converter the app hands in, so Word, PDF and Excel can never disagree. Every word comes from the catalogue (packs/i18n, report.file.*), so a Swedish profile gets
Swedish. Written with no extra library (a Word and Excel file are zip files of XML). BUILT here, not borrowed: about three hundred lines, and python-docx and openpyxl would be new dependencies."""
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from .. import i18n
from . import model
from . import reports as R

MIN_COLUMN = 900                       # twips (about 16 mm): the narrowest a column may be
MARGIN = 900                           # twips left and right (about 16 mm)
PAGES = {"portrait": (11906, 16838), "landscape": (16838, 11906)}
WEIGHTS = {"date_applied": 12, "title": 26, "employer": 20, "place": 20, "source": 17, "link": 11, "stage": 15, "last_change": 12, "contact": 16, "notes": 24, "cv_sent": 14,
           "date": 12, "round": 12, "read": 14, "matches": 14, "what": 60}
INTERVIEW_KEYS = ["date", "title", "employer", "round"]
SEARCH_KEYS = ["date", "read", "matches"]
OTHER_KEYS = ["date", "what"]
DATE_KEYS = ("date_applied", "last_change", "date")
CENTRE_KEYS = ("link",)
NAVY, HEAD_FILL, BAND_FILL, LINE, MUTED = "1F3A5F", "E3EAF2", "F5F7FA", "D5DAE0", "5A6573"
ATTR = "style"                        # the spreadsheet border attribute
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _x(text):
    return escape(str(text), {'"': "&quot;"})


# ------------------------------------------------------------------------------------------------ the layout
def _widths(keys, total):
    """Column widths in twips: in proportion to what each column usually holds, none under MIN_COLUMN, adding up to exactly `total`."""
    weights = [WEIGHTS.get(k, 15) for k in keys]
    fixed, free = {}, list(range(len(keys)))
    while free:
        pool = total - sum(fixed.values())
        share = {i: pool * weights[i] / sum(weights[j] for j in free) for i in free}
        small = [i for i in free if share[i] < MIN_COLUMN]
        if not small:
            break
        for i in small:
            fixed[i] = MIN_COLUMN
            free.remove(i)
    out = [fixed.get(i) or int(share[i]) for i in range(len(keys))]
    out[max(range(len(keys)), key=lambda i: out[i])] += total - sum(out)
    return out


def _words(lang):
    """Every column, part and stage word of the report files, each asked for by its full key so the wording standard can see that the key is used."""
    def t(key):
        return i18n.t(key, lang)
    cols = {"date_applied": t("report.file.col.date_applied"), "title": t("report.file.col.title"), "employer": t("report.file.col.employer"), "place": t("report.file.col.place"),
            "source": t("report.file.col.source"), "link": t("report.file.col.link"), "stage": t("report.file.col.stage"), "last_change": t("report.file.col.last_change"),
            "contact": t("report.file.col.contact"), "notes": t("report.file.col.notes"), "cv_sent": t("report.file.col.cv_sent"), "date": t("report.file.col.date"),
            "round": t("report.file.col.round"), "read": t("report.file.col.read"), "matches": t("report.file.col.matches"), "what": t("report.file.col.what")}
    parts = {"applications": t("report.file.part.applications"), "interviews": t("report.file.part.interviews"), "searches": t("report.file.part.searches"), "other": t("report.file.part.other")}
    stages = {"applied": t("report.file.stage.applied"), "screening": t("report.file.stage.screening"), "interviewing": t("report.file.stage.interviewing"), "offer": t("report.file.stage.offer"),
              "accepted": t("report.file.stage.accepted"), "declined_by_me": t("report.file.stage.declined_by_me"), "rejected": t("report.file.stage.rejected"),
              "withdrawn": t("report.file.stage.withdrawn"), "closed_no_reply": t("report.file.stage.closed_no_reply"), "job_closed": t("report.file.stage.job_closed")}
    return cols, parts, stages


def _cell(text, url=None, day=None):
    return {"text": str(text), "url": url if str(url or "").startswith(("http://", "https://")) else None, "date": day}


def _stage_label(stages, app):
    state = app.get("state")
    return stages[state].replace("{n}", str(app.get("round") or 1)) if state in stages else str(state or "")


def build(rep, apps, jobs, today, override=None, cfg=None, runs=None):
    """-> {lang, title, who, range, made, summary, footer, page words, orientation, text_width, sections[{part, title, keys, headings, widths, rows[[cell]], none}]}.
    A cell is {text, url, date}: `date` is the real day (for Excel), `url` the target of a link."""
    lang = i18n.language(cfg)

    def t(key, **fill):
        return i18n.t(key, lang, **fill)

    cols, parts, stage_words = _words(lang)
    pattern = t("report.file.date_pattern")

    def fmt(d):
        try:
            return d.strftime(pattern)
        except ValueError:
            return d.isoformat()

    frm, to, _note, _swapped = R.period_bounds(rep, apps, today, override)
    names = rep.get("column_names") if isinstance(rep.get("column_names"), dict) else {}
    inc = rep.get("include") or ["applications"]
    apps_by_key = (apps or {}).get("applications") or {}

    def day_cell(iso):
        d = model.parse_date(str(iso or "")[:10])
        return _cell(fmt(d), day=d.isoformat()) if d else _cell("")

    def table(part, keys, headings, rows):
        return {"part": part, "title": parts[part], "keys": keys, "headings": headings, "rows": rows, "none": not rows}

    sections, stages = [], {}
    if "applications" in inc:
        keys = list(rep["columns"])
        rows = []
        for r in R.collect(apps, jobs, frm, to, keys):
            app = apps_by_key.get(r["key"]) or {}
            label = _stage_label(stage_words, app)
            stages[label] = stages.get(label, 0) + 1
            row = []
            for k in keys:
                v = r["cells"][k]
                row.append(_cell(t("report.file.link"), v) if k == "link" and v.startswith(("http://", "https://")) else day_cell(v) if k in DATE_KEYS else _cell(label) if k == "stage" else _cell(v))
            rows.append(row)
        sections.append(table("applications", keys, [str(names.get(k) or cols[k]) for k in keys], rows))
    if "interviews" in inc:
        rows = []
        for r in R.collect_interviews(apps, jobs, frm, to, lang=lang):
            when, *values = r["cells"]
            day = day_cell(when)
            rows.append([day if day["date"] else _cell(when), *map(_cell, values)])
        sections.append(table("interviews", INTERVIEW_KEYS, [cols[k] for k in ("date", "title", "employer", "round")], rows))
    if "searches" in inc:
        rows = [[day_cell(c[0]), _cell(c[1]), _cell(c[2])] for c in (r["cells"] for r in R.collect_searches(runs, frm, to))]
        sections.append(table("searches", SEARCH_KEYS, [cols[k] for k in ("date", "read", "matches")], rows))
    if "other" in inc:
        rows = [[day_cell(c[0]), _cell(c[1])] for c in (r["cells"] for r in R.collect_other(cfg, frm, to))]
        sections.append(table("other", OTHER_KEYS, [cols[k] for k in ("date", "what")], rows))

    wide = max(len(s["keys"]) for s in sections) if sections else 0
    orientation = "landscape" if wide >= 5 else "portrait"
    total = PAGES[orientation][0] - 2 * MARGIN
    for s in sections:
        s["widths"] = _widths(s["keys"], total)
    counts = {s["part"]: len(s["rows"]) for s in sections}
    count = counts.get("applications", 0)
    if "applications" not in inc:
        summary = ""
    elif not count:
        summary = t("report.file.summary_none")
    else:
        order = [stage_words[s].replace("{n}", str(n)) for s in model.LABELS for n in ((1, 2, 3, 4, 5, 6, 7, 8, 9) if s == "interviewing" else (1,))]
        shown = sorted(stages.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order))
        text = ", ".join(f"{n} {label}" for label, n in shown)
        summary = t("report.file.summary_one", stages=text) if count == 1 else t("report.file.summary_many", n=count, stages=text)
    name = str(((cfg or {}).get("profile") or {}).get("display_name") or "").strip()
    made = t("report.file.made_by", name=name, date=fmt(today)) if name else t("report.file.made", date=fmt(today))
    return {"lang": lang, "title": t("report.file.title"), "who": rep["recipient"] if rep.get("for") == "other" and rep.get("recipient") else t("report.file.for_me"),
            "range": t("report.file.period", **{"from": fmt(frm), "to": fmt(to)}), "made": made, "summary": summary, "footer": t("report.file.footer"),
            "page": t("report.file.page"), "of": t("report.file.of"), "none_line": t("report.file.part_none"), "sheet": t("report.file.sheet"), "date_pattern": pattern,
            "orientation": orientation, "text_width": total, "titled": inc != ["applications"], "sections": sections, "count": sum(counts.values()), "counts": counts,
            "none_applications": t("report.file.summary_none")}


# ------------------------------------------------------------------------------------------------ the Word file
def _run(text, size=18, bold=False, color=None, sty=None):
    pr = (f'<w:rStyle w:val="{sty}"/>' if sty else "") + ('<w:b/>' if bold else "") + (f'<w:color w:val="{color}"/>' if color else "") + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{_x(text)}</w:t></w:r>'


def _para(runs, sty=None, after=0, before=0, jc=None, keep=False):
    pr = (f'<w:pStyle w:val="{sty}"/>' if sty else "") + ('<w:keepNext/>' if keep else "") + f'<w:spacing w:before="{before}" w:after="{after}"/>' + (f'<w:jc w:val="{jc}"/>' if jc else "")
    return f"<w:p><w:pPr>{pr}</w:pPr>{runs}</w:p>"


def _borders(**sides):
    return "".join(f'<w:{n} w:val="single" w:sz="{sz}" w:space="0" w:color="{c}"/>' for n, (sz, c) in sides.items())


def _table(sec, links):
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in sec["widths"])
    pr = ('<w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblLayout w:type="fixed"/><w:tblBorders>%s</w:tblBorders>'
          '<w:tblCellMar><w:top w:w="70" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
          % (sum(sec["widths"]), _borders(top=(8, NAVY), bottom=(8, NAVY), insideH=(4, LINE))))

    def cell(w, inner, fill=None, borders=""):
        shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
        return f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{f"<w:tcBorders>{borders}</w:tcBorders>" if borders else ""}{shd}<w:vAlign w:val="top"/></w:tcPr>{inner}</w:tc>'

    head = '<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>' + "".join(
        cell(w, _para(_run(h, 17, True, NAVY)), HEAD_FILL, _borders(bottom=(8, NAVY))) for w, h in zip(sec["widths"], sec["headings"])) + "</w:tr>"
    body = ""
    for i, row in enumerate(sec["rows"]):
        cells = ""
        for w, key, c in zip(sec["widths"], sec["keys"], row):
            if c["url"]:
                links.append(c["url"])
                inner = f'<w:hyperlink r:id="rIdL{len(links)}" w:history="1">{_run(c["text"], 18, sty="Hyperlink")}</w:hyperlink>'
            else:
                inner = _run(c["text"], 18)
            cells += cell(w, _para(inner, jc="center" if key in CENTRE_KEYS else None), BAND_FILL if i % 2 else None)
        body += f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{cells}</w:tr>"
    return f"<w:tbl>{pr}<w:tblGrid>{grid}</w:tblGrid>{head}{body}</w:tbl>"


def _document(lay):
    links, body = [], ""
    body += _para(_run(lay["title"], 44, True, NAVY), sty="Title", after=40)
    body += _para(_run(lay["who"], 28, True), after=40)
    body += _para(_run(f'{lay["range"]}   ·   {lay["made"]}', 18, color=MUTED), after=160)
    if lay["summary"]:
        body += _para(_run(lay["summary"], 20), after=200)
    for s in lay["sections"]:
        if lay["titled"]:
            body += _para(_run(s["title"], 24, True, NAVY), sty="Heading2", before=240, after=100, keep=True)
        body += _para(_run(lay["none_line"] if s["part"] != "applications" else lay["none_applications"], 20), after=100) if s["none"] else _table(s, links)
    w, h = PAGES[lay["orientation"]]
    orient = ' w:orient="landscape"' if lay["orientation"] == "landscape" else ""
    sect = (f'<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter"/><w:pgSz w:w="{w}" w:h="{h}"{orient}/>'
            f'<w:pgMar w:top="1000" w:right="{MARGIN}" w:bottom="1100" w:left="{MARGIN}" w:header="500" w:footer="500" w:gutter="0"/></w:sectPr>')
    return f'{XML}<w:document {W_NS}><w:body>{body}<w:p/>{sect}</w:body></w:document>', links


def _footer(lay):
    def fld(instr):
        return f'<w:fldSimple w:instr=" {instr} "><w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r></w:fldSimple>'
    tab = f'<w:tabs><w:tab w:val="right" w:pos="{lay["text_width"]}"/></w:tabs>'
    inner = (_run(lay["footer"], 16, color=MUTED) + '<w:r><w:tab/></w:r>' + _run(lay["page"] + " ", 16, color=MUTED) + fld("PAGE") + _run(" " + lay["of"] + " ", 16, color=MUTED) + fld("NUMPAGES"))
    return (f'{XML}<w:ftr {W_NS}><w:p><w:pPr><w:pStyle w:val="Footer"/>{tab}<w:pBdr><w:top w:val="single" w:sz="4" w:space="6" w:color="{LINE}"/></w:pBdr></w:pPr>{inner}</w:p></w:ftr>')


def _styles():
    return (f'{XML}<w:styles {W_NS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" w:eastAsia="Calibri"/><w:sz w:val="20"/><w:szCs w:val="20"/>'
            '<w:lang w:val="en-GB"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="252" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
            '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Footer"><w:name w:val="footer"/><w:basedOn w:val="Normal"/><w:rPr><w:color w:val="5A6573"/><w:sz w:val="16"/><w:szCs w:val="16"/></w:rPr></w:style>'
            '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="1F5FA8"/><w:u w:val="single"/></w:rPr></w:style></w:styles>')


def write_docx(path, lay):
    """The report as a Word file: title block, summary, a real fixed-width table (shaded heading row repeated on each page, light row lines, link as short text), footer with page numbers."""
    doc, links = _document(lay)
    rels = (f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rIdStyles" Type="{REL}/styles" Target="styles.xml"/><Relationship Id="rIdFooter" Type="{REL}/footer" Target="footer1.xml"/>'
            + "".join(f'<Relationship Id="rIdL{i}" Type="{REL}/hyperlink" Target="{_x(u)}" TargetMode="External"/>' for i, u in enumerate(links, 1)) + "</Relationships>")
    ct = (f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
          '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)
        z.writestr("word/styles.xml", _styles())
        z.writestr("word/footer1.xml", _footer(lay))
        z.writestr("word/_rels/document.xml.rels", rels)


# ------------------------------------------------------------------------------------------------ the Excel file
def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _xl_pattern(pattern):
    return pattern.replace("%d", "dd").replace("%m", "mm").replace("%Y", "yyyy").replace("%y", "yy")


STYLE_IDS = {"title": 1, "who": 2, "muted": 3, "head": 4, "body": 5, "date": 6, "link": 7, "section": 8, "summary": 9}


def _styles_xlsx(pattern):
    fonts = ('<fonts count="6"><font><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="18"/><color rgb="FF%s"/><name val="Calibri"/></font>'
             '<font><b/><sz val="13"/><name val="Calibri"/></font><font><sz val="9"/><color rgb="FF%s"/><name val="Calibri"/></font>'
             '<font><b/><sz val="10"/><color rgb="FF%s"/><name val="Calibri"/></font><font><u/><sz val="10"/><color rgb="FF1F5FA8"/><name val="Calibri"/></font></fonts>' % (NAVY, MUTED, NAVY))
    fills = ('<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
             f'<fill><patternFill patternType="solid"><fgColor rgb="FF{HEAD_FILL}"/><bgColor indexed="64"/></patternFill></fill></fills>')
    borders = ('<borders count="3"><border><left/><right/><top/><bottom/><diagonal/></border>'
               f'<border><left/><right/><top/><bottom {ATTR}="thin"><color rgb="FF{LINE}"/></bottom><diagonal/></border>'
               f'<border><left/><right/><top/><bottom {ATTR}="medium"><color rgb="FF{NAVY}"/></bottom><diagonal/></border></borders>')
    top = '<alignment vertical="top" wrapText="1"/>'

    def xf(font=0, fill=0, border=0, num=0, align=top):
        return (f'<xf numFmtId="{num}" fontId="{font}" fillId="{fill}" borderId="{border}" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"'
                + (' applyNumberFormat="1"' if num else "") + f">{align}</xf>")
    xfs = [xf(), xf(1, align='<alignment vertical="center"/>'), xf(2, align='<alignment vertical="center"/>'), xf(3, align='<alignment vertical="center"/>'),
           xf(4, 2, 2, align='<alignment vertical="center" wrapText="1"/>'), xf(0, 0, 1), xf(0, 0, 1, 164, '<alignment horizontal="left" vertical="top"/>'), xf(5, 0, 1),
           xf(2, align='<alignment vertical="center"/>'), xf(0, align='<alignment vertical="center"/>')]
    return (f'{XML}<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="{_x(_xl_pattern(pattern))}"/></numFmts>'
            f'{fonts}{fills}{borders}<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="{len(xfs)}">{"".join(xfs)}</cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def _serial(iso):
    return (date.fromisoformat(iso) - date(1899, 12, 30)).days


def write_xlsx(path, lay):
    """The report as a spreadsheet: a small title block, then the table with a frozen shaded heading row, column widths, wrapped text, filters, real dates and clickable links."""
    rows, links = [], []
    state = {"r": 0, "filter": None, "freeze": None}

    def text_cell(ref, text, style):
        return f'<c r="{ref}" s="{STYLE_IDS[style]}" t="inlineStr"><is><t xml:space="preserve">{_x(text)}</t></is></c>'

    def add(cells, height=None):
        state["r"] += 1
        rows.append(f'<row r="{state["r"]}"' + (f' ht="{height}" customHeight="1"' if height else "") + f">{cells(state['r'])}</row>")

    add(lambda r: text_cell(f"A{r}", lay["title"], "title"), 28)
    add(lambda r: text_cell(f"A{r}", lay["who"], "who"), 20)
    add(lambda r: text_cell(f"A{r}", f'{lay["range"]}   ·   {lay["made"]}', "muted"), 16)
    if lay["summary"]:
        add(lambda r: text_cell(f"A{r}", lay["summary"], "summary"), 18)
    add(lambda r: "")
    first = True
    for s in lay["sections"]:
        if lay["titled"]:
            add(lambda r, s=s: text_cell(f"A{r}", s["title"], "section"), 20)
        if s["none"]:
            add(lambda r, s=s: text_cell(f"A{r}", lay["none_line"] if s["part"] != "applications" else lay["none_applications"], "summary"))
            add(lambda r: "")
            continue
        add(lambda r, s=s: "".join(text_cell(f"{_col(i)}{r}", h, "head") for i, h in enumerate(s["headings"], 1)), 22)
        head_row = state["r"]
        if first:
            state["freeze"], first = head_row, False
            state["filter"] = f"A{head_row}:{_col(len(s['keys']))}{head_row + len(s['rows'])}"
        for row in s["rows"]:
            def body(r, row=row):
                out = ""
                for i, c in enumerate(row, 1):
                    ref = f"{_col(i)}{r}"
                    if c["date"]:
                        out += f'<c r="{ref}" s="{STYLE_IDS["date"]}"><v>{_serial(c["date"])}</v></c>'
                    elif c["url"]:
                        links.append((ref, c["url"]))
                        out += text_cell(ref, c["text"], "link")
                    else:
                        out += text_cell(ref, c["text"], "body")
                return out
            add(body)
        add(lambda r: "")
    base = lay["sections"][0] if lay["sections"] else None
    widths = base["widths"] if base else [3000]
    cols = "".join(f'<col min="{i}" max="{i}" width="{max(8, round(w / 105, 1))}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    view = ('<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
            + (f'<pane ySplit="{state["freeze"]}" topLeftCell="A{state["freeze"] + 1}" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft"/>' if state["freeze"] else "")
            + "</sheetView></sheetViews>")
    tail = (f'<autoFilter ref="{state["filter"]}"/>' if state["filter"] else "")
    if links:
        tail += "<hyperlinks>" + "".join(f'<hyperlink ref="{ref}" r:id="rIdH{i}"/>' for i, (ref, _u) in enumerate(links, 1)) + "</hyperlinks>"
    tail += '<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/>'
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    sheet = (f'{XML}<worksheet {ns}><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>{view}<sheetFormatPr defaultRowHeight="15"/><cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData>{tail}</worksheet>')
    name = _x(lay["sheet"][:31])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        z.writestr("_rels/.rels", f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'{XML}<workbook {ns}><sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{REL}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", _styles_xlsx(lay["date_pattern"]))
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/worksheets/_rels/sheet1.xml.rels", f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rIdH{i}" Type="{REL}/hyperlink" Target="{_x(u)}" TargetMode="External"/>' for i, (_r, u) in enumerate(links, 1)) + "</Relationships>")
