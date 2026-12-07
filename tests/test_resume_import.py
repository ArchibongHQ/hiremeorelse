# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Tests for tailoring.resume_import (PDF / DOCX master-resume import).

Fixtures are built in-test with the stdlib only (zipfile for DOCX,
a hand-assembled minimal PDF) so the suite needs no third-party
library. One test compiles a real resume PDF with pdflatex when it
is installed and skips otherwise.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from tailoring.master import MasterResumeError
from tailoring.resume_import import (
    extract_text_from_docx,
    extract_text_from_pdf,
    import_master_resume,
    master_from_text,
)

RESUME_LINES = [
    "Ada Lovelace",
    "ada@example.com | +44 20 7946 0000",
    "https://www.linkedin.com/in/ada-lovelace",
    "",
    "Summary",
    "Product manager who ships developer tools.",
    "",
    "Skills",
    "Python, SQL, Product Strategy, Stakeholder Management",
    "",
    "Experience",
    "Senior Product Manager — Analytical Engines Ltd, 2021–2024",
    "• Shipped the query engine used by 40,000 developers",
    "• Cut onboarding time by 30%",
    "",
    "Product Manager — Difference Engine Co, 2019–2021",
    "• Launched the first public API",
    "",
    "Education",
    "BSc Mathematics, University of London",
]


def make_docx_bytes(paragraphs: list[str]) -> bytes:
    """Minimal valid DOCX: one paragraph per line (stdlib zip + XML)."""
    body = "".join(
        f"<w:p><w:r><w:t xml:space=\"preserve\">{xml_escape(p)}</w:t>"
        f"</w:r></w:p>" for p in paragraphs
    )
    document = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<w:document xmlns:w=\"http://schemas.openxmlformats.org/"
        "wordprocessingml/2006/main\"><w:body>"
        + body + "</w:body></w:document>"
    )
    content_types = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/"
        "content-types\"><Default Extension=\"rels\" ContentType="
        "\"application/vnd.openxmlformats-package.relationships+xml\"/>"
        "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
        "<Override PartName=\"/word/document.xml\" ContentType="
        "\"application/vnd.openxmlformats-officedocument.wordprocessingml"
        ".document.main+xml\"/></Types>"
    )
    buf = io.BytesIO()
    rels = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<Relationships xmlns=\"http://schemas.openxmlformats.org/"
        "package/2006/relationships\">"
        "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/"
        "officeDocument/2006/relationships/officeDocument\" "
        "Target=\"word/document.xml\"/></Relationships>"
    )
    doc_rels = (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
        "<Relationships xmlns=\"http://schemas.openxmlformats.org/"
        "package/2006/relationships\"/>"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/document.xml", document)
    return buf.getvalue()


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf_bytes(lines: list[str], flate: bool = True,
                   tj_array: bool = False) -> bytes:
    """Minimal one-page PDF whose content stream shows ``lines``.

    ``tj_array=True`` renders each line as a ``[(a) -20 (b)] TJ``
    array (the shape pdflatex-style producers emit) instead of plain
    ``(line) Tj``.
    """
    ops: list[str] = ["BT /F1 12 Tf 72 720 Td"]
    for line in lines:
        if tj_array:
            mid = max(1, len(line) // 2)
            ops.append(
                f"[({_pdf_escape(line[:mid])}) -20 "
                f"({_pdf_escape(line[mid:])})] TJ T*")
        else:
            ops.append(f"({_pdf_escape(line)}) Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("cp1252")
    if flate:
        stream = zlib.compress(stream)
        filt = " /Filter /FlateDecode"
    else:
        filt = ""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        (f"<< /Length {len(stream)}{filt} >>\nstream\n".encode("ascii")
         + stream + b"\nendstream"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += (f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n".encode())
    return bytes(out)


class TestDocxExtraction(unittest.TestCase):
    def test_extracts_paragraphs_in_order(self) -> None:
        text = extract_text_from_docx(make_docx_bytes(RESUME_LINES))
        self.assertIn("Ada Lovelace", text)
        self.assertIn("ada@example.com", text)
        self.assertIn("Shipped the query engine", text)
        self.assertLess(text.index("Ada Lovelace"),
                        text.index("Shipped the query engine"))

    def test_rejects_bad_zip(self) -> None:
        with self.assertRaises(MasterResumeError):
            extract_text_from_docx(b"this is not a zip")

    def test_rejects_zip_without_document_xml(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("other.txt", "hi")
        with self.assertRaises(MasterResumeError):
            extract_text_from_docx(buf.getvalue())

    def test_rejects_empty_document(self) -> None:
        with self.assertRaises(MasterResumeError):
            extract_text_from_docx(make_docx_bytes(["   ", ""]))


class TestPdfExtraction(unittest.TestCase):
    def test_extracts_flate_stream_tj(self) -> None:
        text = extract_text_from_pdf(make_pdf_bytes(RESUME_LINES))
        for line in ("Ada Lovelace", "ada@example.com",
                     "Shipped the query engine"):
            self.assertIn(line, text)

    def test_extracts_tj_array(self) -> None:
        text = extract_text_from_pdf(
            make_pdf_bytes(RESUME_LINES, tj_array=True))
        self.assertIn("Ada Lovelace", text)
        self.assertIn("ada@example.com", text)

    def test_extracts_uncompressed_stream(self) -> None:
        text = extract_text_from_pdf(
            make_pdf_bytes(RESUME_LINES, flate=False))
        self.assertIn("Ada Lovelace", text)
        self.assertIn("Shipped the query engine", text)

    def test_rejects_non_pdf(self) -> None:
        with self.assertRaises(MasterResumeError):
            extract_text_from_pdf(b"%NOT-A-PDF")

    def test_rejects_encrypted_pdf(self) -> None:
        data = make_pdf_bytes(RESUME_LINES).replace(
            b"%PDF-1.4", b"%PDF-1.4\n/Encrypt 9 0 R", 1)
        with self.assertRaises(MasterResumeError):
            extract_text_from_pdf(data)

    def test_rejects_pdf_without_text_layer(self) -> None:
        with self.assertRaises(MasterResumeError):
            extract_text_from_pdf(make_pdf_bytes(["  "]))

    def test_real_libreoffice_pdf(self) -> None:
        """A genuine Word-style PDF (LibreOffice export, subset font
        with a ToUnicode CMap) imports end to end — skipped when
        LibreOffice is not installed."""
        if shutil.which("soffice") is None:
            self.skipTest("soffice not installed")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "resume.docx"
            src.write_bytes(make_docx_bytes(RESUME_LINES))
            proc = subprocess.run(
                ["soffice", "--headless", "--convert-to", "pdf",
                 "--outdir", tmp, str(src)],
                capture_output=True, text=True, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            pdf_bytes = (Path(tmp) / "resume.pdf").read_bytes()
        master = import_master_resume(pdf_bytes, "resume.pdf")
        self.assertEqual(master.full_name, "Ada Lovelace")
        self.assertEqual(master.email, "ada@example.com")
        self.assertIn("Product Strategy", master.skills)
        roles = master.experience()
        self.assertEqual(len(roles), 2)
        self.assertIn("Shipped the query engine used by 40,000 developers",
                      roles[0]["bullets"])

    def test_real_pdflatex_pdf(self) -> None:
        """A genuine pdflatex resume extracts end to end (skipped
        when pdflatex is not installed)."""
        if shutil.which("pdflatex") is None:
            self.skipTest("pdflatex not installed")
        latex = "\n".join([
            r"\documentclass{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\begin{document}",
            r"\section*{Ada Lovelace}",
            r"ada@example.com --- +44 20 7946 0000",
            r"\section*{Skills}",
            r"Python, SQL, Product Strategy",
            r"\section*{Experience}",
            r"Senior Product Manager --- Analytical Engines Ltd, 2021--2024",
            r"\begin{itemize}",
            r"\item Shipped the query engine used by 40,000 developers",
            r"\end{itemize}",
            r"\end{document}",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "resume.tex"
            src.write_text(latex, encoding="utf-8")
            proc = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                 "resume.tex"],
                cwd=tmp, capture_output=True, text=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout[-2000:])
            pdf_bytes = (Path(tmp) / "resume.pdf").read_bytes()
        master = import_master_resume(pdf_bytes, "resume.pdf")
        self.assertEqual(master.full_name, "Ada Lovelace")
        self.assertEqual(master.email, "ada@example.com")
        self.assertIn("Shipped the query engine", master.all_text())


class TestMasterFromText(unittest.TestCase):
    def test_docx_import_recovers_structure(self) -> None:
        master = import_master_resume(
            make_docx_bytes(RESUME_LINES), "resume.docx")
        self.assertEqual(master.full_name, "Ada Lovelace")
        self.assertEqual(master.email, "ada@example.com")
        self.assertIn("+44 20 7946 0000", master.phone)
        self.assertIn("linkedin.com/in/ada-lovelace", master.linkedin_url)
        self.assertIn("Product Strategy", master.skills)
        self.assertIn("ships developer tools", master.summary)
        roles = master.experience()
        self.assertEqual(len(roles), 2)
        self.assertEqual(roles[0]["role"], "Senior Product Manager")
        self.assertEqual(roles[0]["company"], "Analytical Engines Ltd")
        self.assertEqual(roles[0]["start"], "2021")
        self.assertEqual(roles[0]["end"], "2024")
        self.assertIn("Shipped the query engine used by 40,000 developers",
                      roles[0]["bullets"])
        self.assertEqual(len(master.data["education"]), 1)

    def test_pdf_import_keeps_full_text_for_grounding(self) -> None:
        master = import_master_resume(
            make_pdf_bytes(RESUME_LINES), "resume.pdf")
        self.assertEqual(master.full_name, "Ada Lovelace")
        # Every extracted word stays traceable even where the section
        # parse is thin: grounding tokens cover the raw text.
        self.assertIn("onboarding", master.fact_tokens())
        self.assertIn("30%", master.numbers())

    def test_missing_email_rejected(self) -> None:
        with self.assertRaises(MasterResumeError):
            master_from_text("Ada Lovelace\nNo contact details here\n")

    def test_email_only_first_line_rejected(self) -> None:
        with self.assertRaises(MasterResumeError):
            master_from_text("ada@example.com\nSome text\n")

    def test_empty_text_rejected(self) -> None:
        with self.assertRaises(MasterResumeError):
            master_from_text("   \n  ")

    def test_plain_text_dispatch(self) -> None:
        master = import_master_resume(
            "\n".join(RESUME_LINES).encode("utf-8"), "resume.txt")
        self.assertEqual(master.full_name, "Ada Lovelace")
        self.assertEqual(master.email, "ada@example.com")

    def test_tex_dispatch(self) -> None:
        master = import_master_resume(
            b"Ada Lovelace\nada@example.com\n", "resume.tex")
        self.assertEqual(master.full_name, "Ada Lovelace")

    def test_unsupported_extension_rejected(self) -> None:
        with self.assertRaises(MasterResumeError):
            import_master_resume(b"junk", "resume.odt")

    def test_empty_file_rejected(self) -> None:
        with self.assertRaises(MasterResumeError):
            import_master_resume(b"", "resume.pdf")


if __name__ == "__main__":
    unittest.main()
