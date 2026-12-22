from html.parser import HTMLParser
from pathlib import Path
import re
from xml.sax.saxutils import escape

import markdown
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "oneMind_Project_Guide.md"
OUTPUT = HERE / "oneMind_Project_Guide.pdf"
PURPLE = colors.HexColor("#6241C8")
DARK = colors.HexColor("#28243B")
MUTED = colors.HexColor("#777286")
PALE = colors.HexColor("#F4F0FF")
LINE = colors.HexColor("#E8E4EF")
PAGE_WIDTH, PAGE_HEIGHT = letter
LEFT = RIGHT = 0.72 * inch
USABLE_WIDTH = PAGE_WIDTH - LEFT - RIGHT


class Node:
    def __init__(self, tag, attrs=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.children = []


class MarkdownTree(HTMLParser):
    VOID = {"br", "hr", "img", "meta", "link"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def text_content(node):
    if isinstance(node, str):
        return node
    return "".join(text_content(child) for child in node.children)


def inline_markup(node):
    if isinstance(node, str):
        return escape(node)
    tag = node.tag
    body = "".join(inline_markup(child) for child in node.children)
    if tag in {"strong", "b"}:
        return f"<b>{body}</b>"
    if tag in {"em", "i"}:
        return f"<i>{body}</i>"
    if tag == "code":
        return f'<font name="GuideCode" color="#59439B" backColor="#F1EDFA"> {body} </font>'
    if tag == "a":
        href = escape(node.attrs.get("href", ""), {"\"": "&quot;"})
        return f'<link href="{href}" color="#6241C8">{body}</link>'
    if tag == "br":
        return "<br/>"
    return body


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class BookmarkHeading(Paragraph):
    def __init__(self, text, style, bookmark):
        super().__init__(text, style)
        self.bookmark = bookmark
        self.label = re.sub(r"<[^>]+>", "", text)

    def drawOn(self, canvas, x, y, _sW=0):
        canvas.bookmarkPage(self.bookmark)
        canvas.addOutlineEntry(self.label[:120], self.bookmark, level=0, closed=False)
        super().drawOn(canvas, x, y, _sW)


def get_styles(font, bold, mono):
    styles = getSampleStyleSheet()
    return {
        "body": ParagraphStyle("GuideBody", parent=styles["BodyText"], fontName=font,
                                fontSize=9.2, leading=13.2, textColor=DARK, spaceAfter=7),
        "h1": ParagraphStyle("GuideH1", parent=styles["Heading1"], fontName=bold,
                              fontSize=18, leading=22, textColor=DARK, spaceBefore=13, spaceAfter=8,
                              keepWithNext=True),
        "h2": ParagraphStyle("GuideH2", parent=styles["Heading2"], fontName=bold,
                              fontSize=12.4, leading=16, textColor=PURPLE, spaceBefore=12, spaceAfter=5,
                              keepWithNext=True),
        "h3": ParagraphStyle("GuideH3", parent=styles["Heading3"], fontName=bold,
                              fontSize=10.4, leading=13, textColor=DARK, spaceBefore=8, spaceAfter=4,
                              keepWithNext=True),
        "h4": ParagraphStyle("GuideH4", parent=styles["Heading4"], fontName=bold,
                              fontSize=9.7, leading=12, textColor=DARK, spaceBefore=7, spaceAfter=3,
                              keepWithNext=True),
        "bullet": ParagraphStyle("GuideBullet", parent=styles["BodyText"], fontName=font,
                                   fontSize=9, leading=12.7, textColor=DARK, leftIndent=15,
                                   firstLineIndent=-9, spaceAfter=3),
        "quote": ParagraphStyle("GuideQuote", parent=styles["BodyText"], fontName=font,
                                 fontSize=9, leading=13, textColor=MUTED, leftIndent=10,
                                 rightIndent=8, spaceAfter=7),
        "code": ParagraphStyle("GuideCode", parent=styles["Code"], fontName=mono,
                                fontSize=7.6, leading=10.2, textColor=DARK, backColor=PALE,
                                borderColor=LINE, borderWidth=0.5, borderPadding=8,
                                leftIndent=5, rightIndent=5, spaceBefore=4, spaceAfter=8,
                                splitLongWords=True),
        "table": ParagraphStyle("GuideTable", parent=styles["BodyText"], fontName=font,
                                 fontSize=7.5, leading=10, textColor=DARK, spaceAfter=0),
        "table_head": ParagraphStyle("GuideTableHead", parent=styles["BodyText"], fontName=bold,
                                      fontSize=7.5, leading=10, textColor=colors.white, spaceAfter=0),
        "toc": ParagraphStyle("GuideTOC", parent=styles["BodyText"], fontName=font,
                               fontSize=9, leading=13, textColor=DARK, spaceAfter=2),
        "cover_title": ParagraphStyle("GuideCoverTitle", parent=styles["Title"], fontName=bold,
                                       fontSize=39, leading=44, textColor=DARK, alignment=TA_LEFT),
        "cover_subtitle": ParagraphStyle("GuideCoverSubtitle", parent=styles["BodyText"], fontName=font,
                                          fontSize=17, leading=23, textColor=PURPLE),
        "cover_copy": ParagraphStyle("GuideCoverCopy", parent=styles["BodyText"], fontName=font,
                                      fontSize=11, leading=17, textColor=MUTED),
        "cover_kicker": ParagraphStyle("GuideCoverKicker", parent=styles["BodyText"], fontName=bold,
                                        fontSize=8, leading=11, textColor=PURPLE),
        "center": ParagraphStyle("GuideCenter", parent=styles["BodyText"], fontName=font,
                                 fontSize=8.5, leading=12, textColor=MUTED, alignment=TA_CENTER),
    }


def render_blocks(node, styles, anchors):
    blocks = []
    for child in node.children:
        if isinstance(child, str):
            if child.strip():
                blocks.append(Paragraph(escape(child.strip()), styles["body"]))
            continue
        tag = child.tag
        if tag in {"h1", "h2", "h3", "h4"}:
            content = inline_markup(child)
            if tag == "h2":
                title = text_content(child).strip()
                anchor = anchors[title]
                blocks.append(BookmarkHeading(content, styles["h2"], anchor))
            else:
                blocks.append(Paragraph(content, styles[tag]))
        elif tag == "p":
            content = inline_markup(child)
            if content.strip():
                blocks.append(Paragraph(content, styles["body"]))
        elif tag in {"ul", "ol"}:
            ordered = tag == "ol"
            for index, item in enumerate((part for part in child.children if isinstance(part, Node) and part.tag == "li"), 1):
                content = inline_markup(item).strip()
                bullet = f"{index}." if ordered else "&#8226;"
                blocks.append(Paragraph(f"{bullet} {content}", styles["bullet"]))
        elif tag == "pre":
            code = text_content(child).strip("\n")
            code = escape(code).replace("\n", "<br/>").replace("  ", "&#160;&#160;")
            blocks.append(Paragraph(f'<font name="GuideCode">{code}</font>', styles["code"]))
        elif tag == "table":
            rows = []
            header_rows = 0
            for section in child.children:
                if not isinstance(section, Node) or section.tag not in {"thead", "tbody", "tr"}:
                    continue
                tr_nodes = [section] if section.tag == "tr" else [part for part in section.children if isinstance(part, Node) and part.tag == "tr"]
                if section.tag == "thead":
                    header_rows = len(tr_nodes)
                for row in tr_nodes:
                    cells = [part for part in row.children if isinstance(part, Node) and part.tag in {"th", "td"}]
                    cell_style = styles["table_head"] if section.tag == "thead" or any(cell.tag == "th" for cell in cells) else styles["table"]
                    rows.append([Paragraph(inline_markup(cell), cell_style) for cell in cells])
            if rows:
                count = max(len(row) for row in rows)
                widths = [USABLE_WIDTH / count] * count
                table = Table(rows, colWidths=widths, repeatRows=max(1, header_rows), hAlign="LEFT")
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), PURPLE),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF9FC")]),
                    ("GRID", (0, 0), (-1, -1), 0.35, LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]))
                blocks.extend([Spacer(1, 3), table, Spacer(1, 6)])
        elif tag == "blockquote":
            for paragraph in render_blocks(child, styles, anchors):
                if isinstance(paragraph, Paragraph):
                    paragraph.style = styles["quote"]
                blocks.append(paragraph)
        elif tag == "hr":
            blocks.extend([Spacer(1, 4), HRFlowable(width="100%", thickness=0.6, color=LINE), Spacer(1, 7)])
        elif tag in {"div", "section", "root"}:
            blocks.extend(render_blocks(child, styles, anchors))
    return blocks


def draw_page(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(PURPLE)
    canvas.rect(0, PAGE_HEIGHT - 8, PAGE_WIDTH, 8, fill=1, stroke=0)
    if doc.page > 1:
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.5)
        canvas.line(LEFT, PAGE_HEIGHT - 38, PAGE_WIDTH - RIGHT, PAGE_HEIGHT - 38)
        canvas.setFont("GuideSansBold", 7.5)
        canvas.setFillColor(PURPLE)
        canvas.drawString(LEFT, PAGE_HEIGHT - 30, "oneMind  /  ENGINEERING GUIDE")
        canvas.setFont("GuideSans", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(PAGE_WIDTH - RIGHT, 25, f"oneMind  |  {doc.page}")
    canvas.restoreState()


def main():
    source_text = SOURCE.read_text(encoding="utf-8")
    html = markdown.markdown(source_text, extensions=["tables", "fenced_code"])
    parser = MarkdownTree()
    parser.feed(html)
    root = parser.root

    first_section = next((index for index, node in enumerate(root.children)
                          if isinstance(node, Node) and node.tag == "h2" and text_content(node).strip().startswith("1.")), 0)
    body = Node("root")
    body.children = root.children[first_section:]
    sections = [text_content(node).strip() for node in body.children
                if isinstance(node, Node) and node.tag == "h2"]
    anchors = {title: f"section-{index + 1}-{slug(title)}" for index, title in enumerate(sections)}

    regular = bold = mono = "Helvetica"
    regular_path = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
    bold_path = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
    if regular_path.exists() and bold_path.exists():
        pdfmetrics.registerFont(TTFont("GuideSans", str(regular_path)))
        pdfmetrics.registerFont(TTFont("GuideSansBold", str(bold_path)))
        regular, bold = "GuideSans", "GuideSansBold"
    if regular == "Helvetica":
        pdfmetrics.registerFontFamily("Helvetica", normal="Helvetica", bold="Helvetica-Bold", italic="Helvetica-Oblique", boldItalic="Helvetica-BoldOblique")
        bold = "Helvetica-Bold"
    pdfmetrics.registerFont(TTFont("GuideCode", "/System/Library/Fonts/Supplemental/Courier New.ttf")) if Path("/System/Library/Fonts/Supplemental/Courier New.ttf").exists() else None
    mono = "GuideCode" if "GuideCode" in pdfmetrics.getRegisteredFontNames() else "Courier"
    styles = get_styles(regular, bold, mono)

    doc = SimpleDocTemplate(str(OUTPUT), pagesize=letter, rightMargin=RIGHT, leftMargin=LEFT,
                            topMargin=0.74 * inch, bottomMargin=0.62 * inch,
                            title="oneMind | Engineering, Workflow, and Interview Guide",
                            author="oneMind Project", subject="Project architecture, workflows, and interview preparation")
    story = [Spacer(1, 1.15 * inch),
             Paragraph("AI ENGINEERING  /  PROJECT GUIDE", styles["cover_kicker"]),
             Spacer(1, 14), Paragraph("oneMind", styles["cover_title"]),
             Spacer(1, 9), Paragraph("Engineering, workflow<br/>and interview guide", styles["cover_subtitle"]),
             Spacer(1, 19), HRFlowable(width="52%", hAlign="LEFT", thickness=2, color=PURPLE),
             Spacer(1, 17), Paragraph("A local-first workspace for multi-model chat, grounded document answers, policy review, and model evaluation.", styles["cover_copy"]),
             Spacer(1, 28)]
    cover_rows = [[Paragraph("WHAT IT DOES", styles["cover_kicker"]), Paragraph("HOW IT WORKS", styles["cover_kicker"]), Paragraph("WHY IT MATTERS", styles["cover_kicker"])],
                  [Paragraph("Routes conversations across local and hosted models.", styles["body"]),
                   Paragraph("Retrieves passages, cites evidence, evaluates answers, and stores runs.", styles["body"]),
                   Paragraph("Makes model behavior and knowledge sources easier to inspect.", styles["body"])]]
    cover_table = Table(cover_rows, colWidths=[USABLE_WIDTH / 3] * 3, hAlign="LEFT")
    cover_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([cover_table, Spacer(1, 28), Paragraph("Prepared 23 December 2026  ·  Implementation-focused reference", styles["center"]), PageBreak()])

    story.extend([Paragraph("Contents", styles["h1"]),
                  Paragraph("Jump directly to a section, or use the PDF bookmarks panel.", styles["body"]), Spacer(1, 5)])
    toc_rows = []
    for title in sections:
        anchor = anchors[title]
        linked = f'<link href="#{anchor}" color="#6241C8">{escape(title)}</link>'
        toc_rows.append([Paragraph(linked, styles["toc"])])
    toc = Table(toc_rows, colWidths=[USABLE_WIDTH], hAlign="LEFT")
    toc.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#FAF9FC")]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.extend([toc, PageBreak()])
    story.extend(render_blocks(body, styles, anchors))
    doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    print(f"Created {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
