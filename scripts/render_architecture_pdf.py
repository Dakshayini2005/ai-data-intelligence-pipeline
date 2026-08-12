"""One-off script: render docs/architecture.md into docs/architecture.pdf (<=3 pages)."""
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Preformatted

styles = getSampleStyleSheet()
title_style = ParagraphStyle("TitleSm", parent=styles["Title"], fontSize=16, spaceAfter=10)
h1 = ParagraphStyle("H1sm", parent=styles["Heading1"], fontSize=11.5, spaceBefore=8, spaceAfter=3, textColor="#1a1a1a")
body = ParagraphStyle("BodySm", parent=styles["Normal"], fontSize=8.3, leading=10.6, spaceAfter=4, alignment=TA_LEFT)
mono = ParagraphStyle("Mono", parent=styles["Code"], fontSize=6.3, leading=7.6, spaceAfter=6, fontName="Courier")

doc = SimpleDocTemplate(
    "docs/architecture.pdf", pagesize=letter,
    leftMargin=0.55 * inch, rightMargin=0.55 * inch, topMargin=0.5 * inch, bottomMargin=0.5 * inch,
)

story = []
with open("docs/architecture.md") as f:
    text = f.read()

lines = text.split("\n")
i = 0
while i < len(lines):
    line = lines[i]
    if line.strip() == "```":
        code_lines = []
        i += 1
        while i < len(lines) and lines[i].strip() != "```":
            code_lines.append(lines[i])
            i += 1
        story.append(Preformatted("\n".join(code_lines), mono))
        i += 1
        continue
    if line.startswith("# "):
        story.append(Paragraph(line[2:].strip(), title_style))
    elif line.startswith("## "):
        story.append(Paragraph(line[3:].strip(), h1))
    elif line.strip().startswith("- "):
        story.append(Paragraph("&bull;&nbsp;" + line.strip()[2:], body))
    elif line.strip() == "":
        pass
    else:
        rendered = line
        while "**" in rendered:
            rendered = rendered.replace("**", "<b>", 1)
            if "**" in rendered:
                rendered = rendered.replace("**", "</b>", 1)
        story.append(Paragraph(rendered, body))
    i += 1

doc.build(story)
print("built docs/architecture.pdf")
