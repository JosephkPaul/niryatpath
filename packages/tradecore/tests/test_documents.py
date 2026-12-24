"""The readers of official documents, with small samples. The last tests read the real files, if they are there."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from tradecore.documents.build import read_passages
from tradecore.documents.eu_law import read_eu_law
from tradecore.documents.markup import tidy
from tradecore.documents.pdf import Paragraph
from tradecore.documents.sections import LIMIT, Block, Section, cut
from tradecore.documents.treaty import _blocks, read_handbook, read_treaty
from tradecore.documents.web_page import read_web_page
from tradecore.library import DocumentPassage, Part, load_documents, path_of, shared_dir


def texts(section: Section) -> list[str]:
    return [block.text for block in section.blocks]


# Cutting -------------------------------------------------------------------------------------------------------------


def test_a_passage_from_the_middle_of_a_list_repeats_the_words_that_open_it() -> None:
    items = [Block(f"({letter}) {letter * 230};", page=7 + (letter > "d"), level=1) for letter in "abcdefgh"]
    section = Section("Article 9", "Labels", (Block("1. A label shows:", page=7), *items), part="Chapter 2")
    pieces = list(cut(section))
    assert [piece.page for piece in pieces] == [7, 8]
    assert all(piece.heading == "Article 9: Labels" and len(piece.text) <= LIMIT for piece in pieces)
    assert pieces[0].text.startswith("1. A label shows:\n(a)")
    assert pieces[1].text.startswith("1. A label shows:\n[…]\n(e)")
    assert "".join(piece.text for piece in pieces).count(";") == len(items)


def test_a_long_paragraph_is_cut_between_sentences_only() -> None:
    sentence = (
        "The proof under Art. 5 of Regulation No 7 costs 3.50 euros, i.e. less than before, for every parcel."
    )
    section = Section("Article 1", "", (Block(" ".join([sentence] * 30)),), part="Articles")
    pieces = [piece.text.removeprefix("[…] ") for piece in cut(section)]
    assert len(pieces) == 3
    assert all(re.fullmatch(rf"(?:{re.escape(sentence)} ?)+", piece) for piece in pieces)


def test_every_passage_of_a_table_has_its_header() -> None:
    header = "Product | Limit"
    rows = [Block(f"Product {n} {'x' * 100} | {n} mg/kg", header=header) for n in range(20)]
    pieces = list(cut(Section("Annex I", "Limits", (Block(header), *rows), part="Annex I")))
    assert len(pieces) == 3
    assert all(piece.text.startswith(f"{header}\nProduct ") for piece in pieces)


# PDF files -----------------------------------------------------------------------------------------------------------


def text(x: float, y: float, words: str, *, size: float = 12, bold: bool = False, mark: str = "") -> str:
    """A line of text. ``mark`` is a small raised number behind it."""
    escaped = re.sub(r"([\\()])", r"\\\1", words)
    raised = f"5 Ts /Plain 7 Tf ({mark}) Tj 0 Ts" if mark else ""
    return f"BT /{'Bold' if bold else 'Plain'} {size} Tf {x} {y} Td ({escaped}) Tj {raised} ET"


def rule(x1: float, y1: float, x2: float, y2: float) -> str:
    return f"{x1} {y1} m {x2} {y2} l S"


def write_pdf(path: Path, *pages: list[str]) -> Path:
    bold = "<< /Type /FontDescriptor /FontName /Helvetica-Bold /Flags 32 /StemV 140 >>"
    font = "<< /Type /Font /Subtype /Type1 /Encoding /WinAnsiEncoding /BaseFont"
    fonts = f"/Plain {font} /Helvetica >> /Bold {font} /Helvetica-Bold /FontDescriptor {bold} >>"
    kids = " ".join(f"{3 + 2 * number} 0 R" for number in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
    ]
    for number, page in enumerate(pages):
        content = "\n".join(page)
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {4 + 2 * number} 0 R "
            f"/Resources << /Font << {fonts} >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        ]
    body, places = "%PDF-1.4\n", []
    for number, content in enumerate(objects, start=1):
        places.append(f"{len(body):010} 00000 n \n")
        body += f"{number} 0 obj\n{content}\nendobj\n"
    size = len(objects) + 1
    table = f"xref\n0 {size}\n0000000000 65535 f \n{''.join(places)}"
    path.write_text(
        f"{body}{table}trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n",
        encoding="ascii",
        newline="\n",
    )
    return path


TREATY = (
    [
        text(260, 780, "CHAPTER 3"),
        text(240, 750, "RULES OF ORIGIN"),
        text(255, 710, "ARTICLE 3.22"),
        text(215, 680, "Record keeping requirements"),
        text(72, 640, "1."),
        text(100, 640, "An importer shall keep the claim and all records about the origin of non-"),
        text(72, 620, "originating materials, as set out in the rules of origin, for three years.", mark="1"),
        text(72, 590, "2."),
        text(100, 590, "An exporter shall also keep:"),
        text(100, 560, "(a)"),
        text(128, 560, "the invoice; and"),
        text(100, 530, "(b)"),
        text(128, 530, "a proof that the goods did not change on their way through other"),
        text(72, 84, "1", size=7),
        text(76, 80, "Materials from a third country.", size=10),
        text(270, 30, "& /en 63"),
    ],
    [
        text(128, 780, "countries."),
        text(255, 740, "ARTICLE 3.23"),
        text(285, 710, "Quotas"),
        text(72, 670, "The quotas are:"),
        *(rule(72, y, 500, y) for y in (640, 610, 560)),
        *(rule(x, 560, x, 640) for x in (72, 250, 500)),
        text(80, 620, "Product"),
        text(258, 620, "Yearly quota"),
        text(80, 592, "Shrimps and"),
        text(80, 575, "prawns"),
        text(258, 592, "1,000 tonnes"),
        text(72, 480, "QVC ="),
        text(115, 480, "FOB - VNM"),
        rule(113, 476, 180, 476),
        text(130, 464, "FOB"),
        text(270, 30, "& /en 64"),
    ],
)


def test_treaty_articles_with_their_pages(tmp_path: Path) -> None:
    records, quotas = read_treaty(write_pdf(tmp_path / "treaty.pdf", *TREATY), pages=[1, 2])
    assert (records.name, records.title, records.part) == (
        "Article 3.22",
        "Record keeping requirements",
        "Chapter 3",
    )
    assert texts(records) == [
        "1. An importer shall keep the claim and all records about the origin of non-originating materials, as set out "
        "in the rules of origin, for three years.",
        "Note: Materials from a third country.",
        "2. An exporter shall also keep:",
        "(a) the invoice; and",
        "(b) a proof that the goods did not change on their way through other countries.",
    ]
    assert records.blocks[4].level > records.blocks[2].level
    assert (quotas.name, quotas.title, quotas.blocks[0].page) == ("Article 3.23", "Quotas", 2)


def test_tables_and_formulas_of_the_treaty(tmp_path: Path) -> None:
    *_, quotas = read_treaty(write_pdf(tmp_path / "treaty.pdf", *TREATY), pages=[1, 2])
    assert texts(quotas) == [
        "The quotas are:",
        "Product | Yearly quota",
        "Shrimps and prawns | 1,000 tonnes",
        "QVC = (FOB - VNM) / FOB",
    ]
    assert [block.header for block in quotas.blocks] == ["", "", "Product | Yearly quota", ""]


def test_a_cell_over_several_rows_stands_in_each_of_them(tmp_path: Path) -> None:
    page = [
        text(255, 740, "ARTICLE 2.5"),
        text(285, 710, "Wine"),
        text(72, 670, "The duties are:"),
        *(rule(72, y, 500, y) for y in (640, 610, 520)),
        *(rule(left, y, right, y) for y in (580, 550) for left, right in ((72, 200), (350, 500))),
        *(rule(x, 520, x, 640) for x in (72, 200, 350, 500)),
        text(80, 620, "Year"),
        text(208, 620, "Below EUR 2.5"),
        text(358, 620, "Above"),
        text(80, 590, "Year 1"),
        text(208, 590, "No concession"),
        text(358, 590, "75 %"),
        text(80, 560, "Year 2"),
        text(358, 560, "69 %"),
        text(80, 530, "Year 3"),
        text(358, 530, "62 %"),
    ]
    (wine,) = read_treaty(write_pdf(tmp_path / "treaty.pdf", page), pages=[1])
    assert texts(wine) == [
        "The duties are:",
        "Year | Below EUR 2.5 | Above",
        "Year 1 | No concession | 75 %",
        "Year 2 | No concession | 69 %",
        "Year 3 | No concession | 62 %",
    ]


def test_a_cell_over_several_rows_goes_on_after_a_page_break(tmp_path: Path) -> None:
    def table(*rows: tuple[str, str, str]) -> list[str]:
        """Below the title and the header, the second column is one cell for all rows."""
        bottom = 580 - 30 * len(rows)
        parts = [
            *(rule(72, y, 500, y) for y in (640, 610, 580, bottom)),
            *(rule(x, bottom, x, 640) for x in (72, 500)),
            *(rule(x, bottom, x, 610) for x in (200, 350)),
            text(80, 620, "Cars"),
            text(80, 590, "Year"),
            text(208, 590, "Below EUR 15,000"),
            text(358, 590, "Above"),
        ]
        for number, cells in enumerate(rows, start=1):
            parts += [
                rule(left, 580 - 30 * number, right, 580 - 30 * number)
                for left, right in ((72, 200), (350, 500))
            ]
            parts += [
                text(x, 590 - 30 * number, cell)
                for x, cell in zip((80, 208, 358), cells, strict=True)
                if cell
            ]
        return parts

    pages = [
        [
            text(255, 740, "ARTICLE 2.5"),
            text(285, 710, "Cars"),
            text(72, 670, "The duties are:"),
            *table(("1", "No concession", "35 %"), ("2", "", "28 %")),
        ],
        table(("3", "", "22 %"), ("4", "", "16 %")),
    ]
    (cars,) = read_treaty(write_pdf(tmp_path / "treaty.pdf", *pages), pages=[1, 2])
    assert [line for line in texts(cars) if line[0].isdigit()] == [
        "1 | No concession | 35 %",
        "2 | No concession | 28 %",
        "3 | No concession | 22 %",
        "4 | No concession | 16 %",
    ]


def test_a_header_with_two_levels_names_every_column(tmp_path: Path) -> None:
    """Like the car quotas of India: the price stands once over two columns, and the total is written before them."""
    page = [
        text(255, 740, "ARTICLE 2.5"),
        text(285, 710, "Cars"),
        text(72, 670, "The quotas are:"),
        *(rule(72, y, 520, y) for y in (640, 580, 550)),
        rule(150, 610, 450, 610),
        *(rule(x, 550, x, 640) for x in (72, 150, 300, 450, 520)),
        *(rule(x, 550, x, 610) for x in (225, 375)),
        text(80, 620, "Year"),
        text(158, 620, "Below EUR 15,000"),
        text(308, 620, "Above"),
        text(458, 610, "Total"),
        text(158, 590, "Duty"),
        text(233, 590, "Quota"),
        text(308, 590, "Duty"),
        text(383, 590, "Quota"),
        *(
            text(x, 560, cell)
            for x, cell in zip(
                (80, 158, 233, 308, 383, 458), ("1", "35 %", "10", "30 %", "20", "30"), strict=True
            )
        ),
    ]
    (cars,) = read_treaty(write_pdf(tmp_path / "treaty.pdf", page), pages=[1])
    header = "Year | Below EUR 15,000: Duty | Below EUR 15,000: Quota | Above: Duty | Above: Quota | Total"
    assert texts(cars) == ["The quotas are:", header, "1 | 35 % | 10 | 30 % | 20 | 30"]
    assert cars.blocks[-1].header == header


def test_annexes_without_articles_are_cut_at_their_notes(tmp_path: Path) -> None:
    page = [
        text(255, 780, "ANNEX 3-A"),
        text(230, 750, "INTRODUCTORY NOTES"),
        text(270, 700, "NOTE 7"),
        text(250, 670, "Tolerances for textiles"),
        text(72, 630, "The tolerance is 10 percent of the weight."),
        text(270, 580, "NOTE 8"),
        text(250, 550, "Other tolerances"),
        text(72, 510, "Trimmings are not counted. The introductory notes also apply to yarn."),
    ]
    seven, eight = read_treaty(write_pdf(tmp_path / "annex.pdf", page), pages=[1])
    assert (seven.name, seven.title, seven.part) == (
        "Annex 3-A, Note 7",
        "Tolerances for textiles",
        "Annex 3-A",
    )
    assert (eight.name, texts(eight)) == (
        "Annex 3-A, Note 8",
        ["Trimmings are not counted. The introductory notes also apply to yarn."],
    )


def test_paragraphs_of_the_indian_handbook(tmp_path: Path) -> None:
    page = [
        text(72, 780, "2.90 Certificates of Origin (CoO)", bold=True),
        text(72, 760, "(a)Certificates are issued online.The fee is fixed."),
        text(72, 720, "QUALITY CONTROL", bold=True),
        text(72, 680, "2.91 Rules of Origin (Preferential)", bold=True),
        text(72, 660, "Each agreement has its own rules, see 2.90 above."),
    ]
    first, second = read_handbook(write_pdf(tmp_path / "handbook.pdf", page), pages=[1])
    assert (first.name, first.title, first.part) == (
        "Paragraph 2.90",
        "Certificates of Origin (CoO)",
        "Paragraphs",
    )
    assert texts(first) == ["(a) Certificates are issued online. The fee is fixed."]
    assert (second.name, texts(second)) == (
        "Paragraph 2.91",
        ["Each agreement has its own rules, see 2.90 above."],
    )


# EU laws -------------------------------------------------------------------------------------------------------------

CONSOLIDATED = """
<html><body><p class="title-doc">A long title and the reasons for the law, which nobody cites.</p>
<div class="eli-subdivision" id="art_2">
  <p class="title-article-norm">Article 2</p>
  <div class="eli-title" id="art_2.tit_1"><p class="stitle-article-norm">Scope</p></div>
  <div class="norm"><span class="no-parag">1. </span><div class="norm inline-element">This Regulation applies to
    goods&nbsp;<a href="#E0001">(<span class="superscript">1</span>)</a> from a third country.</div></div>
  <p class="modref"><a title="32025R2083: REPLACED">▼M1</a></p>
  <div class="norm"><span class="no-parag">2. </span><div class="norm inline-element">It does not apply to:</div>
    <div class="grid-container grid-list">
      <div class="list grid-list-column-1"><span>(a) </span></div>
      <div class="grid-list-column-2"><p class="norm">goods of <b>►M1</b> negligible value ◄ ;</p></div></div>
    <div class="grid-container grid-list">
      <div class="list grid-list-column-1"><span>(b) </span></div>
      <div class="grid-list-column-2"><p class="norm">10 m<span class="superscript">3</span> of gas.</p></div></div>
  </div>
  <p class="footnote" id="E0001">(1) A footnote about goods.</p>
</div>
<div id="anx_I"><p class="title-annex-1">ANNEX I</p><p class="title-annex-2">Controls</p>
  <table>
    <tr><td><b>Country</b></td><td><b>Food</b></td><td><b>Code</b></td><td><b>Hazard</b></td></tr>
    <tr><td>Brazil (BR)</td><td>Nuts</td><td>0801</td><td>Aflatoxins <a href="#R2">(<sup>2</sup>)</a></td></tr>
    <tr><td rowspan="4">India (IN)</td><td>Groundnuts</td><td>1202</td><td></td></tr>
    <tr><td></td><td>2008</td><td>Aflatoxins</td></tr>
    <tr><td></td><td></td><td></td></tr>
    <tr><td>Rice</td><td></td><td>Residues <a href="#R1">(<sup>1</sup>)</a></td></tr>
  </table>
  <p class="norm"><a id="R1">(<sup>1</sup>)</a> At least the listed pesticides. More words that are not needed.</p>
  <p class="norm"><a id="R2">(<sup>2</sup>)</a> Another remark.</p>
</div>
<div id="anx_XVII"><p class="title-annex-1">ANNEX XVII</p><p class="title-annex-2">Restrictions</p>
  <table>
    <tr><td><p>Column 1</p></td><td><p>Column 2</p></td></tr>
    <tr><td><p>43. Azocolourants</p></td><td><p>1. Not above 30 mg/kg in textiles.</p></td></tr>
    <tr><td><p>46.</p><p>(a) Nonylphenol</p><p>(b) Nonylphenol ethoxylates</p></td>
        <td><p>Not in textile processing.</p></td></tr>
  </table>
</div></body></html>
"""

ORIGINAL = """
<html><body><p class="oj-normal">Whereas nobody cites this,</p>
<p class="oj-ti-section-1">CHAPTER I</p><p class="oj-ti-section-2"><span class="oj-bold">General provisions</span></p>
<div class="eli-subdivision" id="art_1"><p class="oj-ti-art">Article 1</p>
  <p class="oj-normal">1. Toys are safe <a href="#ntr5">(<span class="oj-super">5</span>)</a> if they have:</p>
  <table><tr><td><p class="oj-normal">(a)</p></td><td><p class="oj-normal">no sharp edges;</p></td></tr>
         <tr><td><p class="oj-normal">(b)</p></td><td><p class="oj-normal">no small parts.</p></td></tr></table>
</div>
<p class="oj-note"><a id="ntr5">(<span class="oj-super">5</span>)</a> OJ L 1, 1.1.2025, p. 1.</p>
</body></html>
"""


def test_a_footnote_does_not_take_the_header_from_the_rest_of_its_table() -> None:
    def row(text: str) -> Paragraph:
        return Paragraph(text, page=1, indent=0, is_row=True)

    note = Paragraph("Note: Only until 2030.", page=1, indent=0, is_note=True)
    *_, last = _blocks([row("Code | Rule"), row("03.06 | CTH"), note, row("03.07 | CTSH")])
    assert (last.text, last.header) == ("03.07 | CTSH", "Code | Rule")


def test_words_that_a_later_law_has_deleted_leave_no_dashes() -> None:
    assert (
        tidy("Regulation (EC) No 1272/2008 ————— . It applies.")
        == "Regulation (EC) No 1272/2008. It applies."
    )


def read_law(tmp_path: Path, markup: str, *parts: Part) -> list[Section]:
    path = tmp_path / "law.html"
    path.write_text(markup, encoding="utf-8")
    return list(read_eu_law(path, parts))


def test_articles_of_a_consolidated_law_without_marks_and_footnotes(tmp_path: Path) -> None:
    (article,) = read_law(tmp_path, CONSOLIDATED, Part(name="Articles"))
    assert (article.name, article.title, article.anchor, article.part) == (
        "Article 2",
        "Scope",
        "art_2",
        "Articles",
    )
    assert texts(article) == [
        "1. This Regulation applies to goods from a third country.",
        "2. It does not apply to:",
        "(a) goods of negligible value;",
        "(b) 10 m³ of gas.",
    ]
    assert [block.level for block in article.blocks] == [0, 0, 1, 1]


def test_an_original_law_with_a_list_in_a_table(tmp_path: Path) -> None:
    (article,) = read_law(tmp_path, ORIGINAL, Part(name="Articles"))
    assert (article.name, article.title) == ("Article 1", "General provisions")
    assert texts(article) == [
        "1. Toys are safe if they have:",
        "(a) no sharp edges;",
        "(b) no small parts.",
    ]


def test_rows_of_one_country_with_values_that_several_rows_share(tmp_path: Path) -> None:
    part = Part(name="Annex I", rows="India (IN)", shared_columns=["Hazard"])
    (annex,) = read_law(tmp_path, CONSOLIDATED, part)
    assert (annex.name, annex.title, annex.anchor) == ("Annex I", "Controls", "anx_I")
    assert texts(annex) == [
        "Country | Food | Code | Hazard",
        "India (IN) | Groundnuts | 1202 | Aflatoxins",
        "India (IN) | – | 2008 | Aflatoxins",
        "India (IN) | – | – | Aflatoxins",
        "India (IN) | Rice | – | Residues (1)",
        "(1) At least the listed pesticides. More words that are not needed.",
    ]
    assert annex.blocks[4].remarks == ("(1) At least the listed pesticides.",)
    assert annex.blocks[4].header == "Country | Food | Code | Hazard"


def test_an_annex_with_numbered_entries(tmp_path: Path) -> None:
    dyes, nonylphenol = read_law(tmp_path, CONSOLIDATED, Part(name="Annex XVII", has_entries=True))
    assert (dyes.name, dyes.title) == ("Annex XVII, entry 43", "Azocolourants")
    assert texts(dyes) == ["1. Not above 30 mg/kg in textiles."]
    assert (nonylphenol.name, nonylphenol.title) == ("Annex XVII, entry 46", "(a) Nonylphenol")
    assert texts(nonylphenol) == ["(b) Nonylphenol ethoxylates", "Not in textile processing."]


def test_numbered_rows_repeat_the_row_above_them(tmp_path: Path) -> None:
    annex = """<div id="art_1"><p class="title-article-norm">Article 1</p></div>
      <div id="anx_I"><p class="title-annex-1">ANNEX I</p><table>
      <tr><th>Number</th><th>Food</th><th>Limit in mg/kg</th></tr>
      <tr><td>3.2</td><td>Infant formulae</td><td></td></tr>
      <tr><td>3.2.1</td><td>as powder</td><td>0,020</td></tr>
      <tr><td>3.3</td><td>Rice</td><td>0,2</td></tr></table></div>"""
    (section,) = read_law(tmp_path, annex, Part(name="Annex I"))
    header = "Number | Food | Limit in mg/kg"
    assert [block.header for block in section.blocks] == [
        "",
        header,
        f"{header}\n3.2 | Infant formulae",
        header,
    ]


def test_bold_words_are_headings_of_groups_and_of_columns(tmp_path: Path) -> None:
    table = """<p class="norm"><span class="boldface">{group}</span></p><table>
      <tr><td style="font-weight: bold"><p>CN code</p></td><td style="font-weight: bold"><p>Gas</p></td></tr>
      <tr><td><p>{code}</p></td><td><p>Carbon dioxide</p></td></tr></table>"""
    annex = '<div id="art_1"><p class="title-article-norm">Article 1</p></div><div id="anx_I">'
    annex += '<p class="title-annex-1">ANNEX I</p>' + table.format(group="Cement", code="2523")
    annex += table.format(group="Iron and steel", code="7301") + "</div>"
    (section,) = read_law(tmp_path, annex, Part(name="Annex I"))
    assert [block.text for block in section.blocks if block.is_heading] == ["Cement", "Iron and steel"]
    assert [block.text for block in section.blocks if block.header == "CN code | Gas"] == [
        "2523 | Carbon dioxide",
        "7301 | Carbon dioxide",
    ]


def test_a_part_of_an_annex_keeps_the_address_of_the_annex(tmp_path: Path) -> None:
    annex = """<div id="art_1"><p class="title-article-norm">Article 1</p></div><div class="x" id="anx_I">
      <p class="title-annex-1">ANNEX I</p><p class="title-gr-seq-level-1">PART ONE</p><p>Not this.</p>
      <p class="title-gr-seq-level-1"><span>PART TWO</span></p><p>But this.</p>
      <p class="title-gr-seq-level-1">PART THREE</p><p>Not this.</p></div>"""
    part = Part(name="Annex I, Part Two", after="PART TWO", before="PART THREE")
    (section,) = read_law(tmp_path, annex, part)
    assert (section.name, section.anchor, texts(section)) == ("Annex I, Part Two", "anx_I", ["But this."])


def test_a_part_that_the_law_does_not_have_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no Annex II"):
        read_law(tmp_path, CONSOLIDATED, Part(name="Annex II"))
    with pytest.raises(ValueError, match="no articles"):
        read_law(tmp_path, "<html><body><p>Page not found</p></body></html>", Part(name="Articles"))


# Web pages -----------------------------------------------------------------------------------------------------------


def test_a_guidance_page_is_cut_at_its_headings(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        """<html><body><nav>Home</nav><script>track()</script><main>
        <nav><h2>Page contents</h2><a>Dates</a></nav><p>The rules protect forests.</p>
        <h2>Dates</h2><p>They apply from:</p><ul><li>30 December 2026: large companies</li></ul>
        <div class="ecl-file">English (PDF - 246 KB)</div><h3>Exceptions</h3><p>None.</p></main>
        <footer>Contact</footer></body></html>""",
        encoding="utf-8",
    )
    intro, dates, exceptions = read_web_page(path, "Forest rules")
    assert (intro.name, texts(intro)) == ("Forest rules", ["The rules protect forests."])
    assert (dates.name, dates.title) == ("Dates", "Forest rules")
    assert texts(dates) == ["They apply from:", "30 December 2026: large companies"]
    assert (exceptions.name, exceptions.title) == ("Exceptions", "Forest rules – Dates")


# The real documents --------------------------------------------------------------------------------------------------


def passages_of(document_id: str, pages: tuple[int, int] | None = None) -> list[DocumentPassage]:
    """Of the main text only the given pages, because all of it takes ten seconds."""
    shared = shared_dir()
    document = next(document for document in load_documents() if document.id == document_id)
    if shared is None or not path_of(document, shared).is_file():
        pytest.skip("official documents not downloaded")
    if pages:
        document = document.model_copy(update={"pages": [pages], "parts": []})
    return read_passages(document, path_of(document, shared))


@pytest.mark.parametrize(
    ("document_id", "pages", "place", "words"),
    [
        ("fta-main", (56, 64), "Article 3.16, page 56", "preferential tariff treatment"),
        ("fta-main", (56, 64), "Article 3.17, page 58", "claim for preferential tariff treatment"),
        ("fta-main", (56, 64), "Article 3.19, page 61", "Statement on Origin"),
        ("fta-main", (56, 64), "Article 3.22, page 63", "three years"),
        ("fta-main", (56, 64), "Article 3.22, page 64", "a minimum of five years"),
        ("fta-origin-rules", (3, 10), "Annex 3-A, Note 4, page 10", "QVC(FOB)(%) ≤ (FOB − VNM) / FOB ∗ 100"),
        ("fta-other-annexes", (250, 254), "Article 14-A.2, page 251", "carbon border adjustment measures"),
        ("eu-cbam", None, "Article 2", "goods listed in Annex I originating in a third country"),
        ("eu-cbam", None, "Annex VII", "50 tonnes"),
        ("eu-deforestation", None, "Article 38", "shall apply from 30 December 2026"),
        ("eu-reach", None, "Annex XVII, entry 43", "above 30 mg/kg"),
        ("eu-reach", None, "Annex XVII, entry 47", "equal to or greater than 3 mg/kg"),
        ("eu-reach", None, "Annex XVII, entry 51", "in toys and childcare articles"),
        ("eu-food-controls", None, "Annex II", "India (IN) | — Groundnuts (peanuts), shelled | 1202 42 00"),
        ("india-export-procedures", (37, 38), "Paragraph 2.90, page 37", "Certificate"),
        ("guidance-gsp", None, "New GSP-excluded sections", "S‑7b | Rubber and articles thereof"),
    ],
)
def test_known_places_in_the_real_documents(
    document_id: str, pages: tuple[int, int] | None, place: str, words: str
) -> None:
    found = [passage for passage in passages_of(document_id, pages) if passage.place == place]
    assert any(words in passage.text for passage in found), [passage.text[:300] for passage in found]
