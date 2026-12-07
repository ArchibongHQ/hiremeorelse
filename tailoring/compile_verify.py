# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Compile and ATS text-layer verification (PRD §4; Plan §4).

- Compile with pdflatex (Jake's) or Tectonic when available; Typst is
  a fast preview path (``compile_typst`` compiles a Typst source, e.g.
  the preview from ``templates.render_resume_typst``) — it is not a
  LaTeX fallback, and a Typst preview is never reported as the
  canonical Jake's PDF.
- After every compile, run ``pdftotext`` and assert the text layer:
  first substantial line is the candidate's name; email / phone /
  LinkedIn URL extract as literal text in order; section headers are
  present; no ``(cid:`` artifacts; no soft hyphens (U+00AD).
- A draft that fails verification never reaches the approval queue.
- If no LaTeX tool is present on the host, the compile step reports
  that honestly (``tool_available=False``) and the text-layer
  assertions still run against fixture/simulated extraction — the
  assertions are implemented and unit-tested, and a missing tool is
  never reported as a successful compile.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TextAssertion:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class CompileResult:
    tool: str  # "pdflatex" | "tectonic" | "typst" | "none"
    tool_available: bool
    success: bool
    pdf_path: str | None = None
    log: str = ""
    reason: str = ""


def available_tools() -> dict[str, bool]:
    """Checked, not assumed: which external tools exist on this host."""
    return {
        "pdflatex": shutil.which("pdflatex") is not None,
        "tectonic": shutil.which("tectonic") is not None,
        "typst": shutil.which("typst") is not None,
        "pdftotext": shutil.which("pdftotext") is not None,
    }


_BASENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# LaTeX commands that must never appear in compiled sources. The source
# is LLM-drafted or user-edited and may carry a prompt-injected command
# (e.g. from a poisoned job description): \write18 runs a shell command,
# \input/\include can pull local files into the PDF that is later sent
# to an employer. The one exception is our own template's
# \input{glyphtounicode}. pdflatex also runs with -no-shell-escape, and
# Tectonic has no shell escape at all, so \write18 is dead twice over.
_DANGEROUS_LATEX_RE = re.compile(
    r"\\(write18|catcode|openout|openin|read|immediate|input|include)\b")
_ALLOWED_LATEX_INPUT = {"glyphtounicode"}


def _scan_latex_source(latex_source: str) -> str | None:
    """Return a rejection reason if the source has a dangerous command."""
    for match in _DANGEROUS_LATEX_RE.finditer(latex_source):
        cmd = match.group(1)
        if cmd in ("input", "include"):
            arg = latex_source[match.end():].lstrip()
            if arg.startswith("{"):
                name = arg[1:].split("}", 1)[0]
                if name in _ALLOWED_LATEX_INPUT:
                    continue
            return (f"rejected \\{cmd} of {arg[:40]!r}: only "
                    "\\input{glyphtounicode} is allowed")
        return f"rejected \\{cmd}: not allowed in compiled sources"
    return None


def compile_latex(latex_source: str, basename: str = "resume") -> CompileResult:
    """Compile a LaTeX source string to PDF.

    Tries pdflatex, then Tectonic. Runs in a temp dir; the PDF is
    copied out only on success. If neither tool exists, returns
    success=False with tool="none" — never a faked success.
    """
    if not _BASENAME_RE.fullmatch(basename):
        return CompileResult(
            tool="none", tool_available=False, success=False,
            reason=f"invalid basename {basename!r}",
        )
    blocked = _scan_latex_source(latex_source)
    if blocked:
        return CompileResult(
            tool="none", tool_available=False, success=False, reason=blocked,
        )
    tools = available_tools()
    tool = "pdflatex" if tools["pdflatex"] else ("tectonic" if tools["tectonic"] else "none")
    if tool == "none":
        return CompileResult(
            tool="none",
            tool_available=False,
            success=False,
            reason="no LaTeX tool available on this host "
            "(checked for pdflatex and tectonic; neither found)",
        )
    with tempfile.TemporaryDirectory(prefix="hiremeorelse-") as tmp:
        tex_path = Path(tmp) / f"{basename}.tex"
        tex_path.write_text(latex_source, encoding="utf-8")
        if tool == "pdflatex":
            cmd = [
                "pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                "-no-shell-escape",
                "-output-directory", tmp, str(tex_path),
            ]
        else:
            cmd = ["tectonic", "-o", tmp, str(tex_path)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return CompileResult(
                tool=tool, tool_available=True, success=False,
                reason=f"{tool} failed to run: {exc}",
            )
        pdf_path = Path(tmp) / f"{basename}.pdf"
        if proc.returncode != 0 or not pdf_path.exists():
            tail = (proc.stdout + proc.stderr)[-2000:]
            return CompileResult(
                tool=tool, tool_available=True, success=False,
                log=tail, reason=f"{tool} exited {proc.returncode}",
            )
        # Random output name: the old fixed /tmp/hiremeorelse-<basename>.pdf
        # was predictable and symlink-overwriteable. mkstemp creates the
        # file exclusively, so no other process can pre-plant it.
        import os

        fd, out_name = tempfile.mkstemp(
            prefix=f"hiremeorelse-{basename}-", suffix=".pdf")
        os.close(fd)
        out = Path(out_name)
        out.write_bytes(pdf_path.read_bytes())
        return CompileResult(
            tool=tool, tool_available=True, success=True,
            pdf_path=str(out), log=(proc.stdout + proc.stderr)[-500:],
        )


def compile_typst(typst_source: str, basename: str = "resume-preview") -> CompileResult:
    """Compile a Typst source string to PDF (fast preview path).

    Same temp-dir + random-output-name discipline as
    :func:`compile_latex`. Returns ``tool="none"`` when Typst is not
    installed — never a faked success. The preview PDF is labelled a
    preview by its caller; it is not the canonical Jake's PDF.
    """
    if not _BASENAME_RE.fullmatch(basename):
        return CompileResult(
            tool="none", tool_available=False, success=False,
            reason=f"invalid basename {basename!r}",
        )
    if shutil.which("typst") is None:
        return CompileResult(
            tool="none", tool_available=False, success=False,
            reason="typst is not available on this host",
        )
    with tempfile.TemporaryDirectory(prefix="hiremeorelse-typst-") as tmp:
        src_path = Path(tmp) / f"{basename}.typ"
        src_path.write_text(typst_source, encoding="utf-8")
        pdf_path = Path(tmp) / f"{basename}.pdf"
        try:
            proc = subprocess.run(
                ["typst", "compile", str(src_path), str(pdf_path)],
                capture_output=True, text=True, timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return CompileResult(
                tool="typst", tool_available=True, success=False,
                reason=f"typst failed to run: {exc}",
            )
        if proc.returncode != 0 or not pdf_path.exists():
            tail = (proc.stdout + proc.stderr)[-2000:]
            return CompileResult(
                tool="typst", tool_available=True, success=False,
                log=tail, reason=f"typst exited {proc.returncode}",
            )
        import os

        fd, out_name = tempfile.mkstemp(
            prefix=f"hiremeorelse-{basename}-", suffix=".pdf")
        os.close(fd)
        out = Path(out_name)
        out.write_bytes(pdf_path.read_bytes())
        return CompileResult(
            tool="typst", tool_available=True, success=True,
            pdf_path=str(out), log=(proc.stdout + proc.stderr)[-500:],
        )


def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract text with pdftotext. Raises RuntimeError if unavailable."""
    if shutil.which("pdftotext") is None:
        raise RuntimeError("pdftotext is not available on this host")
    proc = subprocess.run(
        ["pdftotext", pdf_path, "-"], capture_output=True, text=True, timeout=60
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pdftotext exited {proc.returncode}: {proc.stderr[:500]}")
    return proc.stdout


def _substantial_lines(text: str) -> list[str]:
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        # A line of only punctuation / a page number is not substantial.
        if stripped and re.search(r"[A-Za-z0-9]", stripped):
            lines.append(stripped)
    return lines


def assert_text_layer(
    text: str,
    *,
    name: str,
    email: str = "",
    phone: str = "",
    linkedin_url: str = "",
    sections: list[str] | None = None,
    date_ranges: list[tuple[str, str]] | None = None,
) -> list[TextAssertion]:
    """The PRD §4 text-layer assertions, over extracted (or fixture) text.

    Works on real ``pdftotext`` output and on simulated extraction
    (fixture text) alike — the assertions are the same either way.

    ``date_ranges`` is a list of ``(start, end)`` pairs (e.g. the
    master resume's experience dates). Each must extract as a range
    (``2021 – 2026``, ``2021--2026`` or ``2021-2026``) — dates that
    detach from each other in the PDF fail the gate, because an ATS
    parser then cannot tell when a role ran.
    """
    assertions: list[TextAssertion] = []
    lines = _substantial_lines(text)
    first = lines[0] if lines else ""
    name_ok = bool(name) and first.lower() == name.strip().lower()
    assertions.append(
        TextAssertion(
            "first_line_is_name", name_ok,
            f"first substantial line is {first!r}, expected {name!r}",
        )
    )
    lowered = text.lower()
    for label, value in (("email", email), ("phone", phone), ("linkedin", linkedin_url)):
        if not value:
            continue
        present = value.lower() in lowered
        assertions.append(
            TextAssertion(f"contact_{label}_present", present,
                          f"{label} {value!r} {'found' if present else 'MISSING'} in text layer")
        )
        # Clean: the value must extract as its own token, not glued to
        # stray glyphs (e.g. an icon font leaking letters into it).
        clean = re.search(
            r"(?<![A-Za-z0-9])" + re.escape(value.lower()) + r"(?![A-Za-z0-9])",
            lowered,
        ) is not None
        assertions.append(
            TextAssertion(f"contact_{label}_clean", clean,
                          f"{label} {value!r} {'extracts cleanly' if clean else 'has stray characters attached'}")
        )
    # Contact fields must appear in order: name, then email, then phone,
    # then LinkedIn (the order they appear in the header).
    order_values = [v.lower() for v in (name, email, phone, linkedin_url) if v]
    positions = [lowered.find(v) for v in order_values]
    in_order = all(p >= 0 for p in positions) and positions == sorted(positions)
    assertions.append(
        TextAssertion("contact_fields_in_order", in_order,
                      f"contact field positions: {positions}")
    )
    for section in sections or []:
        present = section.lower() in lowered
        assertions.append(
            TextAssertion(f"section_{section.lower()}", present,
                          f"section header {section!r} {'found' if present else 'MISSING'}")
        )
    # Dates must extract as ranges, not detached tokens.
    ranges = [(str(s), str(e)) for s, e in (date_ranges or []) if s and e]
    if ranges:
        missing = []
        for start, end in ranges:
            pattern = (
                re.escape(start.lower())
                + r"\s*(?:--|–|—|-)\s*"
                + re.escape(end.lower())
            )
            if not re.search(pattern, lowered):
                missing.append(f"{start}–{end}")
        assertions.append(
            TextAssertion(
                "dates_as_ranges", not missing,
                "all dates extract as ranges"
                if not missing else f"dates not as ranges: {', '.join(missing)}",
            )
        )
    assertions.append(
        TextAssertion("no_cid_artifacts", "(cid:" not in text,
                      "(cid: artifacts present" if "(cid:" in text else "no (cid: artifacts")
    )
    assertions.append(
        TextAssertion("no_soft_hyphens", "\u00ad" not in text,
                      "soft hyphen U+00AD present" if "\u00ad" in text else "no soft hyphens")
    )
    return assertions


def verify_pdf(
    pdf_path: str,
    *,
    name: str,
    email: str = "",
    phone: str = "",
    linkedin_url: str = "",
    sections: list[str] | None = None,
    date_ranges: list[tuple[str, str]] | None = None,
) -> tuple[list[TextAssertion], str]:
    """Run pdftotext on a PDF and assert its text layer.

    Returns (assertions, extracted_text). Raises RuntimeError when
    pdftotext is unavailable — callers must surface that, not pass it.
    """
    text = extract_text_from_pdf(pdf_path)
    assertions = assert_text_layer(
        text, name=name, email=email, phone=phone,
        linkedin_url=linkedin_url, sections=sections,
        date_ranges=date_ranges,
    )
    return assertions, text


def assertions_pass(assertions: list[TextAssertion]) -> bool:
    return all(a.passed for a in assertions)
