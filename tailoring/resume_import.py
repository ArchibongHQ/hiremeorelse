# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
# See LICENSE for the full licence text.
"""Master-resume import from PDF / DOCX / plain text (stdlib only).

Closes the open work recorded in ``docs/phase-2-tailoring.md`` ("Upload
import (PDF/DOCX/plain text)"): a master resume can now be imported
from a PDF or DOCX file, not only from a structured dict or LaTeX
source (see :mod:`tailoring.master`).

Design constraints, kept deliberately narrow:

- **Stdlib only.** The Python sidecar is stdlib-only (see the project
  ``AGENTS.md``), so no ``pypdf`` / ``python-docx`` dependency is
  added. DOCX is a zip of XML (``zipfile`` + ``xml.etree``); PDF text
  is extracted from content streams (``zlib`` for FlateDecode, a
  small literal/hex-string scanner for the ``Tj`` / ``TJ`` operators,
  and each subset font's ToUnicode CMap for the glyph remapping Word,
  LibreOffice, Chrome and pdflatex produce).
- **Best-effort, fail-closed.** The import recovers name + email
  (required — a master without them is rejected), plus phone,
  LinkedIn URL, a summary, skills, experience bullets and education
  where the document's layout allows it. The *full* extracted text is
  always kept in the master's ``raw_text`` field and included in
  ``MasterResume.all_text()``, so grounding checks can trace every
  word even when the section parse misses a bullet.
- **Known limits (reported to the caller, never papered over):**
  PDFs with no extractable text layer (scanned images — OCR is out
  of scope), encrypted PDFs, and PDFs whose fonts remap glyphs with
  neither a ToUnicode CMap nor a Windows-1252-compatible encoding
  are rejected with a plain-language error. DOCX files whose text
  lives in text boxes, headers/footers or embedded objects are
  partially imported (main document paragraphs only).

No network, no subprocess, no LLM call anywhere in this module.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET

from tailoring.master import (
    MasterResume,
    MasterResumeError,
    master_from_latex_source,
    parse_master_resume,
)

SUPPORTED_MASTER_RESUME_EXTENSIONS = (".pdf", ".docx", ".txt", ".md", ".tex")

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_/-]+")
_DATE_SPAN_RE = re.compile(
    r"(\d{4})\s*[–—\-]\s*(\d{4}|present|current|now)", re.IGNORECASE)
_SECTION_HEADING_RE = re.compile(
    r"^(summary|profile|professional summary|objective|skills|technical skills"
    r"|core skills|experience|work experience|employment|employment history"
    r"|education|projects|selected projects)\s*:?\s*$",
    re.IGNORECASE,
)
_BULLET_PREFIX_RE = re.compile(r"^\s*[•·▪‣\-–—*]\s+")

# Minimum extractable text for a PDF to count as having a text layer.
_MIN_PDF_TEXT_CHARS = 10

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# -- DOCX ---------------------------------------------------------------------

def extract_text_from_docx(data: bytes) -> str:
    """Extract the main-document text of a DOCX file, one line per paragraph.

    Raises :class:`MasterResumeError` when ``data`` is not a DOCX file
    (bad zip, no ``word/document.xml``) or carries no paragraph text.
    Text in headers, footers, footnotes, text boxes and embedded
    objects is not read — see the module docstring.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise MasterResumeError(
            "not a DOCX file: could not open it as a zip archive") from exc
    try:
        xml_bytes = archive.read("word/document.xml")
    except KeyError as exc:
        raise MasterResumeError(
            "not a DOCX file: 'word/document.xml' is missing") from exc
    except zipfile.BadZipFile as exc:
        raise MasterResumeError("not a DOCX file: corrupt archive") from exc
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise MasterResumeError(
            f"DOCX document.xml could not be parsed: {exc}") from exc
    lines: list[str] = []
    for para in root.iter(f"{_W_NS}p"):
        parts: list[str] = []
        for node in para.iter():
            tag = node.tag
            if tag == f"{_W_NS}t":
                parts.append(node.text or "")
            elif tag == f"{_W_NS}tab":
                parts.append("\t")
            elif tag == f"{_W_NS}br":
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            lines.append(line)
    text = "\n".join(lines)
    if len(text.strip()) < _MIN_PDF_TEXT_CHARS:
        raise MasterResumeError(
            "no text found in the DOCX main document — the resume may "
            "store its text in text boxes or images, which this import "
            "does not read")
    return text


# -- PDF ----------------------------------------------------------------------
# Real-world resumes come from Word / LibreOffice / Chrome / pdflatex,
# which subset their fonts and remap every glyph through a ToUnicode
# CMap (hex strings of 1- or 2-byte codes, e.g. <010203040506>). A
# scanner that reads those bytes as Latin-1 returns garbage, so the
# extractor below parses each font's ToUnicode CMap and decodes
# through it; fonts without a CMap fall back to Windows-1252.

_TF_RE = re.compile(rb"/([A-Za-z0-9_]+)\s+[\d.]+\s+Tf\b")
_HEX_RE = re.compile(rb"<([0-9A-Fa-f\s]+)>")


def _pdf_objects(data: bytes) -> dict[int, bytes]:
    """Indirect object bodies, keyed by object number."""
    objects: dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+)\s+0\s+obj\b(.*?)endobj", data, re.S):
        try:
            objects[int(match.group(1))] = match.group(2)
        except ValueError:
            continue
    return objects


def _pdf_stream_body(obj_body: bytes) -> bytes | None:
    """Decompressed stream of one object body, or None when it has none."""
    match = re.search(rb"stream\r?\n(.*?)endstream", obj_body, re.S)
    if match is None:
        return None
    raw = match.group(1)
    if raw.endswith(b"\r\n"):
        raw = raw[:-2]
    elif raw.endswith(b"\n") or raw.endswith(b"\r"):
        raw = raw[:-1]
    if b"/FlateDecode" in obj_body[: match.start()]:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return None
    return raw


def _parse_cmap(cmap_text: str) -> tuple[dict[int, str], int]:
    """Parse a ToUnicode CMap: ({code: character}, code byte-length).

    Handles ``begincodespacerange`` (code length), ``beginbfchar``
    (single mappings) and ``beginbfrange`` (sequential ranges and
    array ranges). Destinations are UTF-16BE; an odd-length
    destination falls back to Latin-1.
    """
    mapping: dict[int, str] = {}
    code_len = 1
    range_match = re.search(
        r"begincodespacerange\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
        cmap_text)
    if range_match:
        code_len = max(1, len(range_match.group(1)) // 2)

    def _dst(hextext: str) -> str:
        raw = bytes.fromhex(hextext)
        if len(raw) % 2 == 1:
            return raw.decode("latin-1", errors="replace")
        return raw.decode("utf-16-be", errors="replace")

    bfchar = re.search(
        r"beginbfchar(.*?)endbfchar", cmap_text, re.S)
    if bfchar:
        for src, dst in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bfchar.group(1)):
            mapping[int(src, 16)] = _dst(dst)
    bfrange = re.search(
        r"beginbfrange(.*?)endbfrange", cmap_text, re.S)
    if bfrange:
        body = bfrange.group(1)
        for lo, hi, dst in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                body):
            start, stop = int(lo, 16), int(hi, 16)
            first = bytes.fromhex(dst)
            step = 2 if len(first) % 2 == 0 else 1
            for offset, code in enumerate(range(start, stop + 1)):
                value = int.from_bytes(first, "big") + offset
                chunk = value.to_bytes(
                    max(step, (value.bit_length() + 7) // 8), "big")
                mapping[code] = _dst(chunk.hex())
        for lo, hi, array in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]",
                body, re.S):
            start = int(lo, 16)
            for offset, dst in enumerate(re.findall(
                    r"<([0-9A-Fa-f]+)>", array)):
                mapping[start + offset] = _dst(dst)
    return mapping, code_len


def _font_cmaps(data: bytes) -> dict[str, tuple[dict[int, str], int]]:
    """Resource name -> (ToUnicode mapping, code byte-length).

    Page ``/Font`` dictionaries map names (``/F1``) to font objects;
    each font object may point at a ToUnicode CMap stream. Fonts
    without a CMap are absent here and decode as Windows-1252.
    """
    objects = _pdf_objects(data)
    name_to_font: dict[str, int] = {}
    font_dict_bodies: list[bytes] = []
    for body in objects.values():
        inline = re.search(rb"/Font\s*<<([^>]*)>>", body, re.S)
        if inline:
            font_dict_bodies.append(inline.group(1))
        ref = re.search(rb"/Font\s+(\d+)\s+0\s+R", body)
        if ref and int(ref.group(1)) in objects:
            font_dict_bodies.append(objects[int(ref.group(1))])
    for font_dict in font_dict_bodies:
        for name, num in re.findall(
                rb"/([A-Za-z0-9_]+)\s+(\d+)\s+0\s+R", font_dict):
            name_to_font[name.decode("latin-1")] = int(num)
    cmaps: dict[str, tuple[dict[int, str], int]] = {}
    for name, font_num in name_to_font.items():
        font_body = objects.get(font_num)
        if font_body is None:
            continue
        ref = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", font_body)
        if ref is None:
            continue
        cmap_body = objects.get(int(ref.group(1)))
        if cmap_body is None:
            continue
        stream = _pdf_stream_body(cmap_body)
        if stream is None:
            continue
        try:
            text = stream.decode("latin-1")
        except UnicodeDecodeError:
            continue
        mapping, code_len = _parse_cmap(text)
        if mapping:
            cmaps[name] = (mapping, code_len)
    return cmaps


def _pdf_text_events(content: bytes) -> list[tuple[str, str | None, bytes]]:
    """Ordered text events of one content stream.

    Returns ``("text", font_name, raw_bytes)`` for every string shown
    by ``Tj`` / ``TJ`` / ``'`` / ``"``, and ``("nl", None, b"")`` for
    each ``T*`` line break and each ``BT`` / ``ET`` text-object
    boundary. Producers such as LibreOffice and Word emit one
    ``BT...ET`` block per visual line (positioned with ``Td`` rather
    than ``T*``), so the object boundary is itself a line break.
    Raw bytes are NOT decoded here: the caller decodes through the
    active font's ToUnicode CMap (or the Windows-1252 fallback),
    because the same byte means different characters under different
    fonts.
    """
    events: list[tuple[str, str | None, bytes]] = []
    font: str | None = None
    i, n = 0, len(content)

    def read_literal(start: int) -> tuple[bytes, int]:
        """Read a ``(...)`` string; return (raw bytes, end offset)."""
        depth = 1
        j = start + 1
        raw = bytearray()
        while j < n and depth > 0:
            ch = content[j:j + 1]
            if ch == b"\\":
                nxt = content[j + 1:j + 2]
                if nxt == b"n":
                    raw.extend(b"\n")
                    j += 2
                elif nxt == b"r":
                    raw.extend(b"\r")
                    j += 2
                elif nxt == b"t":
                    raw.extend(b"\t")
                    j += 2
                elif nxt in (b"(", b")", b"\\"):
                    raw.extend(nxt)
                    j += 2
                elif nxt.isdigit():
                    digits = bytearray()
                    for c in content[j + 1:j + 4]:
                        if 48 <= c <= 55:
                            digits.append(c)
                        else:
                            break
                    if digits:
                        raw.append(int(bytes(digits), 8) & 0xFF)
                        j += 1 + len(digits)
                    else:
                        j += 2
                else:
                    j += 2  # line continuation / unknown escape: drop it
                continue
            if ch == b"(":
                depth += 1
                raw.extend(ch)
            elif ch == b")":
                depth -= 1
                if depth:
                    raw.extend(ch)
            else:
                raw.extend(ch)
            j += 1
        return bytes(raw), j

    def read_hex(start: int) -> tuple[bytes, int]:
        """Read a ``<...>`` string; return (raw bytes, end offset)."""
        end = content.find(b">", start + 1)
        if end == -1:
            return b"", n
        hexpart = re.sub(rb"[^0-9A-Fa-f]", b"", content[start + 1:end])
        if len(hexpart) % 2:
            hexpart += b"0"
        try:
            return bytes.fromhex(hexpart.decode("ascii")), end + 1
        except ValueError:
            return b"", end + 1

    while i < n:
        byte = content[i:i + 1]
        if byte == b"/":
            tf = _TF_RE.match(content, i)
            if tf:
                font = tf.group(1).decode("latin-1")
                i = tf.end()
                continue
            i += 1
        elif byte == b"(":
            raw, j = read_literal(i)
            if re.match(rb"\s*(Tj|TJ|'|\")", content[j:j + 12]):
                events.append(("text", font, raw))
            i = j
        elif byte == b"<" and content[i + 1:i + 2] not in (b"<", b""):
            raw, j = read_hex(i)
            if raw and re.match(rb"\s*(Tj|TJ|'|\")", content[j:j + 12]):
                events.append(("text", font, raw))
            i = j
        elif byte == b"[":
            parts: list[bytes] = []
            j = i + 1
            closed = False
            while j < n:
                ch = content[j:j + 1]
                if ch == b"(":
                    raw, j = read_literal(j)
                    parts.append(raw)
                elif ch == b"<" and content[j + 1:j + 2] not in (b"<", b""):
                    raw, j = read_hex(j)
                    if raw:
                        parts.append(raw)
                elif ch == b"]":
                    closed = True
                    j += 1
                    break
                else:
                    j += 1
            if closed and parts and re.match(rb"\s*TJ", content[j:j + 8]):
                for part in parts:
                    events.append(("text", font, part))
            i = j
        elif byte == b"T" and content[i + 1:i + 2] == b"*":
            events.append(("nl", None, b""))
            i += 2
        elif byte == b"B" and re.match(rb"BT(?=[\s\r\n])", content[i:i + 4]):
            events.append(("nl", None, b""))
            i += 2
        elif byte == b"E" and re.match(rb"ET(?=[\s\r\n]|$)", content[i:i + 4]):
            events.append(("nl", None, b""))
            i += 2
        else:
            i += 1
    return events


def _decode_pdf_string(raw: bytes, font: str | None,
                       cmaps: dict[str, tuple[dict[int, str], int]]) -> str:
    """Decode one shown string through its font's ToUnicode CMap.

    Without a CMap the bytes decode as Windows-1252 (never raises).
    Codes the CMap does not cover are dropped.
    """
    if font is not None and font in cmaps:
        mapping, code_len = cmaps[font]
        chars: list[str] = []
        usable = len(raw) - (len(raw) % code_len)
        for offset in range(0, usable, code_len):
            code = int.from_bytes(raw[offset:offset + code_len], "big")
            if code in mapping:
                chars.append(mapping[code])
        return "".join(chars)
    return raw.decode("cp1252", errors="replace")


def _pdf_content_streams(data: bytes) -> list[bytes]:
    """Decompressed content streams of a PDF (FlateDecode or plain)."""
    objects = _pdf_objects(data)
    streams: list[bytes] = []
    for body in objects.values():
        stream = _pdf_stream_body(body)
        if stream is not None and (b"Tj" in stream or b"TJ" in stream):
            streams.append(stream)
    if streams:
        return streams
    # Fallback for files whose objects do not parse cleanly: scan the
    # raw bytes for stream markers the way the first version did.
    for match in re.finditer(rb"stream\r?\n", data):
        start = match.end()
        end = data.find(b"endstream", start)
        if end == -1:
            continue
        raw = data[start:end]
        if raw.endswith(b"\r\n"):
            raw = raw[:-2]
        elif raw.endswith(b"\n") or raw.endswith(b"\r"):
            raw = raw[:-1]
        header = data[max(0, match.start() - 400):match.start()]
        if b"/FlateDecode" in header:
            try:
                streams.append(zlib.decompress(raw))
            except zlib.error:
                continue
        else:
            streams.append(raw)
    return streams


def extract_text_from_pdf(data: bytes) -> str:
    """Extract the text layer of a PDF, one line per text line where the
    layout allows it.

    Handles plain and Flate-compressed streams, ``Tj`` / ``TJ``
    (including hex-string arrays) and subset fonts through their
    ToUnicode CMaps — the shape Word, LibreOffice, Chrome and
    pdflatex produce.

    Raises :class:`MasterResumeError` for a non-PDF file, an encrypted
    PDF, or a PDF with no extractable text (scanned image, or a font
    encoding this scanner cannot read).
    """
    if not data.startswith(b"%PDF-"):
        raise MasterResumeError("not a PDF file: missing the %PDF header")
    if re.search(rb"/Encrypt\s", data[:4096]):
        raise MasterResumeError(
            "encrypted PDF: unlock it and re-upload an unencrypted copy")
    cmaps = _font_cmaps(data)
    lines: list[str] = []
    for stream in _pdf_content_streams(data):
        current: list[str] = []
        for kind, font, raw in _pdf_text_events(stream):
            if kind == "nl":
                if current:
                    # Strings shown together on one line join with no
                    # separator: a TJ array splits mid-word at kerning
                    # boundaries, and the spaces are inside the strings.
                    lines.append("".join(current).strip())
                    current = []
                continue
            current.append(_decode_pdf_string(raw, font, cmaps))
        if current:
            lines.append("".join(current).strip())
    text = "\n".join(ln for ln in lines if ln.strip())
    if len(text.strip()) < _MIN_PDF_TEXT_CHARS:
        raise MasterResumeError(
            "no extractable text found in the PDF — it may be a scanned "
            "image (OCR is not supported) or use a font encoding this "
            "import cannot read")
    return text


# -- plain text -> structured master -------------------------------------------

def _split_sections(lines: list[str]) -> dict[str, list[str]]:
    """Group lines under recognised resume headings (lowercased key)."""
    sections: dict[str, list[str]] = {"_head": []}
    current = "_head"
    for line in lines:
        heading = _SECTION_HEADING_RE.match(line.strip())
        if heading:
            current = heading.group(1).lower()
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return sections


def _parse_experience(lines: list[str]) -> list[dict]:
    """Best-effort experience parse: a non-bullet line starts a role;
    bullet lines attach to it. Header forms handled: "Role — Company",
    "Role at Company", "Role, Company". Dates (YYYY–YYYY/present) are
    pulled out of the header when present."""
    roles: list[dict] = []
    current: dict | None = None
    for raw in lines:
        line = raw.strip()
        if not line:
            if current is not None:
                roles.append(current)
                current = None
            continue
        if _BULLET_PREFIX_RE.match(line):
            bullet = _BULLET_PREFIX_RE.sub("", line).strip()
            if current is None:
                current = {"company": "", "role": "", "start": "",
                           "end": "", "location": "", "bullets": []}
            current["bullets"].append(bullet)
            continue
        if current is not None:
            roles.append(current)
        start = end = ""
        span = _DATE_SPAN_RE.search(line)
        header = line
        if span:
            start, end = span.group(1), span.group(2)
            header = _DATE_SPAN_RE.sub("", line).strip(" ,–—-|")
        role, company = header, ""
        for sep in (" — ", " – ", " | ", " at "):
            if sep in header:
                role, company = (p.strip() for p in header.split(sep, 1))
                break
        else:
            if ", " in header:
                role, company = (p.strip() for p in header.rsplit(", ", 1))
        current = {"company": company, "role": role, "start": start,
                   "end": end, "location": "", "bullets": []}
    if current is not None:
        roles.append(current)
    return roles


def master_from_text(text: str) -> MasterResume:
    """Build a MasterResume from extracted plain text.

    Name is the first content line; email is the first address found
    anywhere in the text. Both are required. Skills, summary,
    experience and education are recovered from recognised headings
    when present; the full text is always kept as ``raw_text`` so
    grounding covers every word even where the section parse is thin.
    """
    if not text or not text.strip():
        raise MasterResumeError("master resume text is empty")
    lines = [ln.strip() for ln in text.splitlines()]
    content_lines = [ln for ln in lines if ln]
    if not content_lines:
        raise MasterResumeError("master resume text is empty")
    name = re.sub(r"^[#*_`]+", "", content_lines[0]).strip(" #*_`")
    email_match = _EMAIL_RE.search(text)
    if not name or _EMAIL_RE.fullmatch(name) or not email_match:
        raise MasterResumeError(
            "could not recover name and email from the resume text; "
            "supply a structured master resume instead")
    phone_match = _PHONE_RE.search(text)
    linkedin_match = _LINKEDIN_RE.search(text)
    sections = _split_sections(content_lines[1:])
    skills: list[str] = []
    seen_skills: set[str] = set()
    for key in ("skills", "technical skills", "core skills"):
        for line in sections.get(key, []):
            for token in re.split(r"[,•|;/\n]", line):
                token = token.strip(" \t-–—*")
                if 1 < len(token) <= 40 and token.lower() not in seen_skills:
                    seen_skills.add(token.lower())
                    skills.append(token)
    summary = ""
    for key in ("summary", "profile", "professional summary", "objective"):
        if sections.get(key):
            summary = " ".join(sections[key])
            break
    experience: list[dict] = []
    for key in ("experience", "work experience", "employment",
                "employment history"):
        if sections.get(key):
            experience = _parse_experience(sections[key])
            break
    education = [
        {"degree": ln} for ln in sections.get("education", []) if ln.strip()
    ]
    projects = [
        {"name": ln} for ln in sections.get("projects", [])
        + sections.get("selected projects", []) if ln.strip()
    ]
    master = parse_master_resume({
        "full_name": name,
        "email": email_match.group(0),
        "phone": phone_match.group(0).strip() if phone_match else "",
        "linkedin_url": linkedin_match.group(0) if linkedin_match else "",
        "summary": summary,
        "skills": skills,
        "experience": experience,
        "education": education,
        "projects": projects,
    })
    master.data["raw_text"] = text.strip()
    master.profile.master_resume_text = master.all_text()
    return master


def import_master_resume(data: bytes, filename: str) -> MasterResume:
    """Import a master resume from file bytes, dispatched on extension.

    ``.pdf`` / ``.docx`` are parsed by the extractors in this module;
    ``.txt`` / ``.md`` are decoded as UTF-8; ``.tex`` delegates to
    :func:`tailoring.master.master_from_latex_source`. Anything else
    raises :class:`MasterResumeError`.
    """
    if not isinstance(data, bytes) or not data:
        raise MasterResumeError("master resume file is empty")
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return master_from_text(extract_text_from_pdf(data))
    if name.endswith(".docx"):
        return master_from_text(extract_text_from_docx(data))
    if name.endswith((".txt", ".md")):
        try:
            text = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise MasterResumeError(
                f"master resume must be UTF-8 text: {exc}") from exc
        return master_from_text(text)
    if name.endswith(".tex"):
        try:
            text = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise MasterResumeError(
                f"LaTeX source must be UTF-8 text: {exc}") from exc
        return master_from_latex_source(text)
    raise MasterResumeError(
        "unsupported master-resume file type: use "
        + ", ".join(SUPPORTED_MASTER_RESUME_EXTENSIONS))
