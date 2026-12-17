#!/usr/bin/env python3
"""Render the short Cold Chain CDC to a styled, self-contained HTML and PDF."""

from pathlib import Path

import markdown
from weasyprint import HTML

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "doc" / "cdc-coldchain-version-courte.md"
HTML_OUTPUT = ROOT / "doc" / "cdc-coldchain-version-courte.html"
PDF_OUTPUT = ROOT / "doc" / "cdc-coldchain-version-courte.pdf"

COVER = """
<header class="cover">
  <div class="eyebrow">Cold Chain Monitoring</div>
  <h1>Cahier des charges</h1>
  <p class="subtitle">Supervision de la chaîne du froid, détection d'incidents et gestion des alertes</p>
  <p class="badge">Version courte · Règles alignées sur le TP</p>
  <div class="meta">
    <span>Version 1.5</span>
    <span>17 décembre 2026</span>
    <span>Équipe Cold Chain</span>
  </div>
</header>
"""

CSS = """
@page {
  size: A4;
  margin: 18mm 16mm 20mm 16mm;
  @top-right {
    content: "Cahier des charges — version courte";
    font-size: 7.5pt;
    color: #94a3b8;
  }
  @bottom-left {
    content: "Cold Chain Monitoring";
    font-size: 7.5pt;
    color: #94a3b8;
  }
  @bottom-right {
    content: "Page " counter(page) " / " counter(pages);
    font-size: 7.5pt;
    color: #94a3b8;
  }
}

@page:first {
  margin-top: 22mm;
  @top-right { content: ""; }
  @bottom-left { content: ""; }
  @bottom-right { content: ""; }
}

html {
  font-family: "DejaVu Sans", sans-serif;
  font-size: 10pt;
  line-height: 1.5;
  color: #1f2937;
}

body { margin: 0; }

.cover {
  padding-bottom: 14pt;
  margin-bottom: 10pt;
  border-bottom: 3pt solid #0e7490;
}

.eyebrow {
  font-size: 9pt;
  font-weight: bold;
  letter-spacing: 1.5pt;
  text-transform: uppercase;
  color: #0e7490;
  margin-bottom: 8pt;
}

.cover h1 {
  font-size: 28pt;
  line-height: 1.1;
  color: #0f3d4c;
  margin: 0 0 8pt;
  border: none;
  padding: 0;
}

.subtitle {
  font-size: 12pt;
  color: #334155;
  margin: 0 0 12pt;
  text-align: left;
}

.badge {
  display: inline-block;
  font-size: 9pt;
  font-weight: bold;
  color: #ffffff;
  background: #0e7490;
  border-radius: 3pt;
  padding: 4pt 9pt;
  margin: 0 0 12pt;
  text-align: left;
}

.meta {
  font-size: 8.5pt;
  color: #64748b;
}

.meta span + span::before {
  content: "  ·  ";
  color: #cbd5e1;
}

h2, h3 {
  font-family: "DejaVu Sans", sans-serif;
  color: #0f3d4c;
  page-break-after: avoid;
  orphans: 3;
  widows: 3;
}

h2 {
  font-size: 14pt;
  margin: 16pt 0 6pt;
  padding-bottom: 3pt;
  border-bottom: 1.2pt solid #d7e5ea;
}

h3 {
  font-size: 10.5pt;
  margin: 11pt 0 4pt;
  color: #155e75;
}

p {
  margin: 0 0 6pt;
  text-align: justify;
  hyphens: auto;
  orphans: 3;
  widows: 3;
}

ul, ol {
  margin: 0 0 8pt 0;
  padding-left: 16pt;
}

li {
  margin: 0 0 2.5pt;
  orphans: 2;
  widows: 2;
}

strong { color: #0f172a; }

hr {
  border: 0;
  border-top: 1pt solid #e2e8f0;
  margin: 12pt 0;
}

a {
  color: #0e7490;
  text-decoration: none;
}

code {
  font-family: "DejaVu Sans Mono", monospace;
  font-size: 8.5pt;
  color: #0f3d4c;
  background: #f1f5f9;
  border-radius: 2pt;
  padding: 1pt 3pt;
}

pre {
  font-family: "DejaVu Sans Mono", monospace;
  font-size: 8.5pt;
  line-height: 1.45;
  color: #0f3d4c;
  background: #f8fafc;
  border: 1pt solid #e2e8f0;
  border-left: 3pt solid #0e7490;
  border-radius: 2pt;
  padding: 8pt 10pt;
  margin: 6pt 0 10pt;
  page-break-inside: avoid;
  white-space: pre-wrap;
}

pre code {
  background: none;
  padding: 0;
  font-size: inherit;
}

table {
  width: 100%;
  border-collapse: collapse;
  margin: 6pt 0 12pt;
  font-size: 8.8pt;
  page-break-inside: avoid;
}

thead { display: table-header-group; }

tr { page-break-inside: avoid; }

th {
  background: #e6f0f4;
  color: #0f3d4c;
  text-align: left;
  font-weight: bold;
  padding: 5pt 6pt;
  border: 0.75pt solid #cbd5e1;
}

td {
  padding: 4.5pt 6pt;
  border: 0.75pt solid #dbe3e8;
  vertical-align: top;
}

tbody tr:nth-child(even) { background: #f8fafc; }

blockquote {
  margin: 6pt 0 10pt;
  padding: 6pt 10pt;
  border-left: 3pt solid #0e7490;
  background: #f0f9fc;
  color: #155e75;
}

em { color: #475569; }
"""


def main() -> None:
    text = SOURCE.read_text(encoding="utf-8")

    # Drop the markdown cover block: the generated cover is richer and avoids
    # duplicating the title and metadata.
    separator = "\n---\n"
    separator_index = text.find(separator)
    if separator_index != -1:
        text = text[separator_index + len(separator):]

    body = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "sane_lists"],
    )

    html_document = (
        '<!DOCTYPE html>\n'
        '<html lang="fr">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "  <title>Cahier des charges — Cold Chain Monitoring</title>\n"
        '  <meta name="author" content="Équipe Cold Chain">\n'
        '  <meta name="description" content="Version courte du cahier des charges Cold Chain Monitoring : supervision de la chaîne du froid, incidents et escalade des alertes.">\n'
        '  <meta name="keywords" content="chaîne du froid, supervision, température, incidents, escalade, Django">\n'
        '  <meta name="generator" content="WeasyPrint">\n'
        "  <style>\n" + CSS + "  </style>\n"
        "</head>\n"
        "<body>\n"
        + COVER
        + body
        + "\n</body>\n</html>\n"
    )

    HTML_OUTPUT.write_text(html_document, encoding="utf-8")

    document = HTML(
        string=html_document,
        base_url=str(ROOT),
    ).render()
    document.write_pdf(str(PDF_OUTPUT))

    print(f"HTML: {HTML_OUTPUT} ({HTML_OUTPUT.stat().st_size} bytes)")
    print(f"PDF:  {PDF_OUTPUT} ({PDF_OUTPUT.stat().st_size} bytes, {len(document.pages)} pages)")


if __name__ == "__main__":
    main()
