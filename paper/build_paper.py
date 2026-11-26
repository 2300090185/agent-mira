"""Build the two-column Word version of the research paper (layout modelled on IJSREM papers).

Usage: python paper/build_paper.py
Reads paper/paper_source.md (exported from the paper doc) and paper/figures/*.png
(drawn by evaluation/analysis/paper_figures.py). Writes paper/AIML-66_Agent_Mira_Research_Paper.docx.
"""
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.section import WD_SECTION  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_TAB_ALIGNMENT  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Inches, Pt, RGBColor  # noqa: E402

HERE = Path(__file__).parent
SRC = HERE / "paper_source.md"
FIG = HERE / "figures"
OUT = HERE / "AIML-66_Agent_Mira_Research_Paper.docx"
FONT = "Times New Roman"
COL_W = 3.36  # inches, one column of the two-column body

EQUATIONS = [
    [r"$\mathrm{stop}_{t+1} \Leftrightarrow s_t \geq S \;\vee\; u_{a,t} \geq U \;\vee\; \tau_t \geq T \;\vee\; e_t \geq E$",
     r"$\vee\; k_t \geq K \;\vee\; \max_{\sigma}\, c_t(\sigma) > R \;\vee\; n_t \geq N$"],
    [r"$h_i = \mathrm{SHA256}(\mathrm{canon}(e_i \setminus h_i))$",
     r"$e_i.\mathrm{prev} = h_{i-1}, \quad h_0 = \mathrm{GENESIS}$"],
]
PLACEHOLDER = re.compile(r"\[(Author|Guide|Edit this|Thank your|email)[^\]]*\]")


# ----------------------------------------------------------------------------- helpers
def render_equation(lines, path):
    plt.rcParams["mathtext.fontset"] = "stix"
    fig = plt.figure(figsize=(3.2, 0.26 * len(lines) + 0.08), dpi=300)
    for i, line in enumerate(lines):
        fig.text(0.5, 1 - (i + 0.62) / len(lines) * (1 - 0.04), line, ha="center", va="center", fontsize=10)
    fig.savefig(path, transparent=False, facecolor="white")
    plt.close(fig)


def clean(text):
    text = text.replace("&#91;", "[").replace("\\[", "[").replace("\\]", "]").replace("\\_", "_").replace("\\\\", "\\")
    text = text.replace("(Fig. 1)", "(Fig 3.1)").replace("(Fig. 2)", "(Fig 8.1)")
    text = text.replace("(Fig. 3)", "(Fig 8.2)").replace("Fig. 4 shows", "Fig 8.3 shows").replace("; Fig. 5)", "; Fig 8.4)")
    text = text.replace("Read top to bottom:", "Fig 3.1 reads top to bottom:")
    return text


def set_cols(section, num, space=0.25):
    sect = section._sectPr
    for c in sect.findall(qn("w:cols")):
        sect.remove(c)
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), str(num))
    cols.set(qn("w:space"), str(int(space * 1440)))
    sect.append(cols)


def margins(section):
    section.page_width, section.page_height = Inches(8.27), Inches(11.69)
    section.top_margin = section.bottom_margin = Inches(0.75)
    section.left_margin = section.right_margin = Inches(0.65)


def new_section(doc, cols):
    s = doc.add_section(WD_SECTION.CONTINUOUS)
    margins(s)
    set_cols(s, cols)
    return s


def add_runs(p, text, size=10, base_bold=False, base_italic=False):
    """Inline **bold** and *italic*; highlight [placeholders] the authors must fill."""
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
        if not part:
            continue
        bold, italic = base_bold, base_italic
        if part.startswith("**"):
            part, bold = part[2:-2], True
        elif part.startswith("*"):
            part, italic = part[1:-1], True
        pieces = PLACEHOLDER.split(part)
        marks = PLACEHOLDER.findall(part)
        pos = 0
        for m in PLACEHOLDER.finditer(part):
            pre = part[pos:m.start()]
            if pre:
                r = p.add_run(pre); r.bold, r.italic, r.font.size = bold, italic, Pt(size)
            r = p.add_run(m.group(0)); r.bold, r.italic, r.font.size = bold, italic, Pt(size)
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
            pos = m.end()
        rest = part[pos:]
        if rest:
            r = p.add_run(rest); r.bold, r.italic, r.font.size = bold, italic, Pt(size)
        del pieces, marks


def para(doc, text="", size=10, align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=4, before=0, **kw):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_after, pf.space_before, pf.line_spacing = Pt(after), Pt(before), 1.0
    if text:
        add_runs(p, text, size, **kw)
    return p


def heading(doc, text):
    p = para(doc, "", align=WD_ALIGN_PARAGRAPH.LEFT, before=8, after=4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text.upper())
    r.bold, r.font.size = True, Pt(10)


def list_item(doc, text, label):
    p = para(doc, "", after=2)
    p.paragraph_format.left_indent = Inches(0.25)
    p.paragraph_format.first_line_indent = Inches(-0.2)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(0.25))
    r = p.add_run(label + "\t")
    r.font.size = Pt(10)
    add_runs(p, text)


def caption(doc, text, before=2, after=8):
    p = para(doc, "", align=WD_ALIGN_PARAGRAPH.CENTER, before=before, after=after)
    p.paragraph_format.keep_with_next = text.startswith("Table")
    label, _, rest = text.partition(" ")
    num, _, body = rest.partition(" ")
    r = p.add_run(f"{label} {num} ")
    r.bold, r.font.size = True, Pt(9)
    r = p.add_run(body)
    r.font.size = Pt(9)


def shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def table(doc, rows, widths, size=8):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.width = Inches(widths[j])
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            add_runs(p, val, size, base_bold=(i == 0))
            if i == 0:
                shade(c, "E7E6E6")
    # keep table rows from splitting where possible
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit")
        trPr.append(cs)
    para(doc, "", after=2)
    return t


def picture(doc, path, width, cap):
    p = para(doc, "", align=WD_ALIGN_PARAGRAPH.CENTER, before=4, after=0)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Inches(width))
    caption(doc, cap)


def equation(doc, path, number):
    p = para(doc, "", align=WD_ALIGN_PARAGRAPH.LEFT, before=2, after=6)
    ts = p.paragraph_format.tab_stops
    ts.add_tab_stop(Inches(COL_W / 2), WD_TAB_ALIGNMENT.CENTER)
    ts.add_tab_stop(Inches(COL_W), WD_TAB_ALIGNMENT.RIGHT)
    p.add_run("\t")
    p.add_run().add_picture(str(path), width=Inches(2.85))
    r = p.add_run(f"\t({number})")
    r.font.size = Pt(10)


def page_number_footer(section):
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Page ")
    r.font.size = Pt(9)
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        run = p.add_run()
        run.font.size = Pt(9)
        if tag:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), tag)
            run._r.append(fc)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = text
            run._r.append(it)


# ----------------------------------------------------------------------------- parse source
def blocks(md):
    """Yield (kind, payload) blocks from the exported markdown."""
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            j = i + 1
            while not lines[j].startswith("```"):
                j += 1
            yield "equation", None
            i = j + 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [clean(c.strip()) for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            yield "table", rows
            continue
        m = re.match(r"^(\d+)\.\s+(.*)", line)
        if m:
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i]):
                items.append(clean(re.sub(r"^\d+\.\s+", "", lines[i])))
                i += 1
            yield "olist", items
            continue
        if line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(clean(lines[i][2:]))
                i += 1
            yield "ulist", items
            continue
        if line.startswith("#"):
            yield "h" + str(len(line) - len(line.lstrip("#"))), clean(line.lstrip("#").strip())
        else:
            yield "p", clean(line)
        i += 1


# table captions in the paper, renumbered by section ("Table 1: ...") and column widths per table
TABLE_LAYOUT = {
    1: ([1.15, 2.21], False),
    2: ([0.8, 1.0, 1.56], False),
    3: ([1.45, 0.6, 1.31], False),
    4: ([0.75, 0.6, 2.01], False),
    5: ([2.0, 1.25, 1.25, 1.5, 0.97], True),
    6: ([0.7, 1.45, 0.75, 2.0, 2.05], True),
    7: ([1.05, 4.7, 0.6], True),
}

# figures uploaded into the doc as images: alt-text prefix -> (file, Word caption)
IMAGES = {
    "Task success on development and held-out": (
        "fig_dev_vs_heldout.png",
        "Fig 8.2 Task success on development and held-out fixtures; error bars are Wilson 95% confidence "
        "intervals (n = 21 per split)."),
    "How each of the 42 fixtures ended": (
        "fig_stop_reasons.png",
        "Fig 8.3 How each of the 42 fixtures ended in each mode. Limit stops are identical; the candidate "
        "blocks four more fixtures, the rejected and unanswered approvals."),
    "Orchestrator compute per run": (
        "fig_latency.png",
        "Fig 8.4 Orchestrator compute per run: (a) per mode over 210 runs each; (b) per-run difference, "
        "candidate minus baseline, for the same fixture and repetition."),
}


def build():
    md = SRC.read_text(encoding="utf-8")
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(10)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    margins(doc.sections[0])
    set_cols(doc.sections[0], 1)
    page_number_footer(doc.sections[0])

    eq_dir = HERE / "figures"
    eq_paths = []
    for k, lines in enumerate(EQUATIONS, 1):
        path = eq_dir / f"equation_{k}.png"
        render_equation(lines, path)
        eq_paths.append(path)

    items = list(blocks(md))
    title = next(p for k, p in items if k == "h1")

    # ---- title block (one column)
    para(doc, title, size=16, align=WD_ALIGN_PARAGRAPH.CENTER, after=8, base_bold=True)
    para(doc, "[Author 1], [Author 2], [Author 3], [Guide name]", size=11, align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
    para(doc, "Department of Computer Science and Engineering (AI & ML), Koneru Lakshmaiah Education Foundation, "
              "Vaddeswaram, AP, India", size=10, align=WD_ALIGN_PARAGRAPH.CENTER, after=2, base_italic=True)
    para(doc, "Emails: [email addresses]", size=10, align=WD_ALIGN_PARAGRAPH.CENTER, after=6)
    rule = para(doc, "", after=6)
    pPr = rule._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "000000")):
        bottom.set(qn(f"w:{k}"), v)
    bdr.append(bottom)
    pPr.append(bdr)

    new_section(doc, 2)

    # ---- body
    section_no = 0
    table_no = 0
    eq_no = 0
    in_abstract = False
    current_heading = ""
    abstract_first = True
    skip_next_table_caption = False
    pending_table = None
    i = 0
    while i < len(items):
        kind, payload = items[i]
        nxt = items[i + 1] if i + 1 < len(items) else (None, None)

        if kind == "h1":
            pass
        elif kind == "h2":
            current_heading = payload
            in_abstract = payload == "Abstract"
            if in_abstract:
                pass
            else:
                m = re.match(r"^(\d+)\.\s+(.*)", payload)
                if m:
                    section_no = int(m.group(1))
                heading(doc, payload)
        elif kind == "p":
            text = payload
            if re.match(r"^\w{3} \d+, \d{4} ·", text) or text.startswith("**[Author"):
                pass
            elif text.startswith("[embedded content: Fig. 1"):
                new_section(doc, 1)
                picture(doc, FIG / "fig_architecture.png", 5.6,
                        "Fig 3.1 System architecture of Agent Mira. Every tool call passes the termination "
                        "controller and the permission gateway; every step is written to the event store.")
                new_section(doc, 2)
            elif text.startswith("[embedded content: Fig. 2"):
                picture(doc, FIG / "fig_success_by_condition.png", COL_W,
                        "Fig 8.1 Task success by condition for both modes (evaluation run eval_48a24b026837, "
                        "all 42 fixtures; n per condition under each label).")
            elif text.startswith("[image: "):
                alt = text[len("[image: "):]
                for prefix, (fname, cap) in IMAGES.items():
                    if alt.startswith(prefix):
                        picture(doc, FIG / fname, COL_W, cap)
                        break
                else:
                    raise SystemExit(f"no figure mapped for image: {alt}")
            elif re.match(r"^\*Fig\. [345]\.", text):
                pass  # captions of the uploaded figures are written by IMAGES
            elif text.startswith("*Cited from the authors"):
                pass
            elif re.match(r"^\*Table \d+\.", text):
                pass  # handled with its table
            elif text.startswith("**Index terms:**"):
                p = para(doc, "", after=8)
                add_runs(p, "**Key Words:** " + text.split("**", 2)[2].strip())
            elif in_abstract:
                p = para(doc, "", after=4)
                if abstract_first:
                    add_runs(p, "**Abstract** – ", base_italic=False)
                    abstract_first = False
                add_runs(p, text, base_bold=False)
            else:
                para(doc, text)
        elif kind == "equation":
            equation(doc, eq_paths[eq_no], eq_no + 1)
            eq_no += 1
        elif kind == "table":
            table_no += 1
            cap_text = ""
            if nxt[0] == "p" and re.match(r"^\*Table \d+\.", nxt[1]):
                cap_text = nxt[1].strip("*")
                cap_text = re.sub(r"^Table (\d+)\.\s*", "", cap_text)
            widths, wide = TABLE_LAYOUT[table_no]
            if wide:
                new_section(doc, 1)
            caption(doc, f"Table {table_no}: {cap_text}", before=4, after=3)
            table(doc, payload, widths)
            if wide:
                new_section(doc, 2)
        elif kind == "olist":
            refs = current_heading == "References"
            for n, item in enumerate(payload, 1):
                if refs:
                    p = para(doc, "", size=9, after=2)
                    p.paragraph_format.left_indent = Inches(0.3)
                    p.paragraph_format.first_line_indent = Inches(-0.3)
                    r = p.add_run(f"[{n}]\t")
                    r.font.size = Pt(9)
                    p.paragraph_format.tab_stops.add_tab_stop(Inches(0.3))
                    add_runs(p, item, size=9)
                else:
                    list_item(doc, item, f"{n}.")
        elif kind == "ulist":
            for item in payload:
                list_item(doc, item, "•")
        i += 1

    new_section(doc, 2)  # a closing continuous break balances the last page's two columns
    doc.save(OUT)
    print("wrote", OUT)


if __name__ == "__main__":
    build()
