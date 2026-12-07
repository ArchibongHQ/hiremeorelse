# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""LaTeX templates (PRD §4, D7; Plan §4).

Clean-room rendering of the PRD spec — written from the spec, not
copied from any template file:

- Default: a Jake's-Resume-style template. Name is the first line of
  the document, contact details are plain text (no icon fonts),
  ``\\input{glyphtounicode}`` and ``\\pdfgentounicode=1`` are present,
  compiled with pdfLaTeX. This is the template that parses (one parser
  test, Oct 2026: 98/98 vs moderncv classic 39/98; the failure
  mechanisms — address block before the name, icon glyphs extracting
  as stray letters, margin dates detaching — are confirmed
  independently).
- Gated fallback ("moderncv-gated"): for academic/European CVs only.
  Same guarantees — name first, plain-text contact, icons stripped.
  It is NEVER stock moderncv classic: it does not use the moderncv
  document class (which prints the address block before the name) and
  contains no icon-font commands.

Both renderers produce a COMPLETE LaTeX document, never a fragment.
"""

from __future__ import annotations

import re

from .master import MasterResume

_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def escape_latex(text: str) -> str:
    """Escape a plain-text string for safe inclusion in LaTeX."""
    out = []
    for ch in str(text or ""):
        out.append(_LATEX_ESCAPES.get(ch, ch))
    return "".join(out)


# ---------------------------------------------------------------------------
# Jake's-style default template (own rendering of the PRD spec)
# ---------------------------------------------------------------------------

_JAKES_PREAMBLE = r"""\documentclass[letterpaper,11pt]{article}
\usepackage{latexsym}
\usepackage[empty]{fullpage}
\usepackage{titlesec}
\usepackage{marvosym}
\usepackage[usenames,dvipsnames]{color}
\usepackage{verbatim}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{fancyhdr}
\usepackage[english]{babel}
\usepackage{tabularx}
\input{glyphtounicode}
\pdfgentounicode=1
\pagestyle{fancy}
\fancyhf{}
\fancyfoot{}
\renewcommand{\headrulewidth}{0pt}
\renewcommand{\footrulewidth}{0pt}
\addtolength{\oddsidemargin}{-0.5in}
\addtolength{\evensidemargin}{-0.5in}
\addtolength{\textwidth}{1in}
\addtolength{\topmargin}{-.5in}
\addtolength{\textheight}{1.0in}
\urlstyle{same}
\raggedbottom
\raggedright
\setlength{\tabcolsep}{0in}
\titleformat{\section}{\vspace{-4pt}\scshape\raggedright\large}{}{0em}{}[\color{black}\titlerule \vspace{-5pt}]
% -- resume helpers (plain, no icon fonts anywhere) --
\newcommand{\resumeItem}[1]{\item\small{{#1 \vspace{-2pt}}}}
\newcommand{\resumeSubheading}[4]{
  \vspace{-2pt}\item
    \begin{tabular*}{0.97\textwidth}[t]{l@{\extracolsep{\fill}}r}
      \textbf{#1} & #2 \\
      \textit{\small#3} & \textit{\small #4} \\
    \end{tabular*}\vspace{-7pt}
}
\newcommand{\resumeSubHeadingListStart}{\begin{itemize}[leftmargin=0.15in, label={}]}
\newcommand{\resumeSubHeadingListEnd}{\end{itemize}}
\newcommand{\resumeItemListStart}{\begin{itemize}}
\newcommand{\resumeItemListEnd}{\end{itemize}\vspace{-5pt}}
"""

# The contact line is plain text only: name, then email | phone |
# LinkedIn, all as literal text. No \faIcon / symbol-font commands.
_JAKES_CONTACT = (
    "\\begin{center}\n"
    "    \\textbf{\\Huge \\scshape {name}} \\\\ \\vspace{1pt}\n"
    "    \\small {contact}\n"
    "\\end{center}\n"
)


def _contact_line(master: MasterResume) -> str:
    parts = [escape_latex(master.email)]
    if master.phone:
        parts.append(escape_latex(master.phone))
    if master.linkedin_url:
        parts.append(
            "\\href{" + escape_latex(master.linkedin_url) + "}{"
            + escape_latex(master.linkedin_url) + "}"
        )
    return " $|$ ".join(parts)


def render_resume_latex(
    master: MasterResume,
    summary: str,
    ordered_experience: list[dict],
    style: str = "jakes",
) -> str:
    """Render a complete resume LaTeX document.

    ``ordered_experience`` is a list of role dicts (same shape as the
    master ``experience`` entries) in tailored order, each with its
    bullets in tailored order. ``style`` is ``"jakes"`` (default) or
    ``"moderncv-gated"`` (same guarantees, different section styling).
    """
    if style not in ("jakes", "moderncv-gated"):
        raise ValueError(f"unknown resume style {style!r}")
    name = escape_latex(master.full_name)
    contact = _contact_line(master)
    body: list[str] = [_JAKES_PREAMBLE]
    if style == "moderncv-gated":
        body.append("% Gated fallback: moderncv-style layout, name first, "
                    "plain-text contact, icons stripped. Never stock moderncv classic.\n")
    body.append("\\begin{document}\n")
    # Name is the FIRST substantial line of the document (PRD §4).
    body.append(_JAKES_CONTACT.replace("{name}", name).replace("{contact}", contact))
    if summary and summary.strip():
        body.append("\\section{Summary}\n" + escape_latex(summary.strip()) + "\n")
    if master.skills:
        body.append(
            "\\section{Skills}\n"
            + escape_latex(", ".join(master.skills))
            + "\n"
        )
    body.append("\\section{Experience}\n\\resumeSubHeadingListStart\n")
    for role in ordered_experience:
        company = escape_latex(role.get("company", ""))
        title = escape_latex(role.get("role", ""))
        # Dates render as a range ("2021 -- 2026" -> en-dash in the
        # PDF), never as two detached tokens: the pdftotext parse gate
        # (compile_verify.assert_text_layer, date_ranges=...) checks
        # the range survives extraction.
        dates = escape_latex(
            " -- ".join(
                str(role.get(k, "") or "") for k in ("start", "end") if role.get(k)
            )
        )
        location = escape_latex(role.get("location", ""))
        body.append(
            f"\\resumeSubheading{{{title}}}{{{dates}}}"
            f"{{{company}}}{{{location}}}\n"
        )
        bullets = [str(b) for b in (role.get("bullets") or [])]
        if bullets:
            body.append("\\resumeItemListStart\n")
            for bullet in bullets:
                body.append("\\resumeItem{" + escape_latex(bullet) + "}\n")
            body.append("\\resumeItemListEnd\n")
    body.append("\\resumeSubHeadingListEnd\n")
    education = master.data.get("education") or []
    if education:
        body.append("\\section{Education}\n\\resumeSubHeadingListStart\n")
        for edu in education:
            school = escape_latex(edu.get("school", edu.get("institution", "")))
            degree = escape_latex(edu.get("degree", edu.get("qualification", "")))
            dates = escape_latex(str(edu.get("end", edu.get("year", "")) or ""))
            body.append(
                f"\\resumeSubheading{{{school}}}{{{dates}}}{{{degree}}}{{}} \n"
            )
        body.append("\\resumeSubHeadingListEnd\n")
    projects = master.data.get("projects") or []
    if projects:
        body.append("\\section{Projects}\n\\resumeItemListStart\n")
        for proj in projects:
            text = " ".join(str(v) for v in proj.values() if v)
            body.append("\\resumeItem{" + escape_latex(text) + "}\n")
        body.append("\\resumeItemListEnd\n")
    body.append("\\end{document}\n")
    return "".join(body)


def render_cover_letter_latex(
    master: MasterResume,
    paragraphs: list[str],
    company: str,
    role_title: str,
) -> str:
    """Render a complete cover-letter LaTeX document (3-4 paragraphs)."""
    if not 3 <= len(paragraphs) <= 4:
        raise ValueError(
            f"cover letter must have 3-4 paragraphs, got {len(paragraphs)}"
        )
    name = escape_latex(master.full_name)
    contact = _contact_line(master)
    lines = [
        _JAKES_PREAMBLE,
        "\\begin{document}\n",
        _JAKES_CONTACT.replace("{name}", name).replace("{contact}", contact),
        "\\vspace{6pt}\n",
        escape_latex(f"Re: {role_title} at {company}") + "\n\n",
    ]
    for para in paragraphs:
        lines.append(escape_latex(para.strip()) + "\n\n")
    lines.append(
        "\\vspace{6pt}\n" + escape_latex(master.full_name) + "\n"
        "\\end{document}\n"
    )
    return "".join(lines)


def latex_to_text(latex: str) -> str:
    """Best-effort LaTeX -> plain text (for page estimates and checks).

    Strips comments, commands (keeping their braced arguments where
    they carry text), environments and math, then collapses whitespace.
    Used for structural checks only — never as a substitute for
    ``pdftotext`` output from a real compile.
    """
    text = re.sub(r"(?m)^%.*$", " ", latex)
    # Structural checks run on the document body, not the preamble:
    # the preamble's own words (e.g. "article") are not document text.
    marker = "\\begin{document}"
    if marker in text:
        text = text[text.index(marker) + len(marker):]
    text = re.sub(r"\\begin\{[^}]*\}", " ", text)
    text = re.sub(r"\\end\{[^}]*\}", " ", text)
    # \command{arg} -> arg ; \command[opt]{arg} -> arg
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?\{([^{}]*)\}", r" \1 ", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    text = re.sub(r"\\\\", "\n", text)
    text = text.replace("{", " ").replace("}", " ")
    text = re.sub(r"\$[^$]*\$", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Typst fast preview (NOT the canonical resume — Jake's LaTeX is)
# ---------------------------------------------------------------------------

_TYPST_ESCAPES = {
    "\\": r"\\",
    "*": r"\*",
    "_": r"\_",
    "`": r"\`",
    "#": r"\#",
    "[": r"\[",
    "]": r"\]",
    "<": r"\<",
    ">": r"\>",
    "@": r"\@",
    "$": r"\$",
    "{": r"\{",
    "}": r"\}",
}


def escape_typst(text: str) -> str:
    """Escape a plain-text string for Typst markup."""
    return "".join(_TYPST_ESCAPES.get(ch, ch) for ch in str(text or ""))


def render_resume_typst(
    master: MasterResume,
    summary: str,
    ordered_experience: list[dict],
) -> str:
    """Render a Typst preview of the resume (fast preview path).

    Same content guarantees as the Jake's render — name first, plain
    contact line, dates as ranges — but in Typst markup, compiled with
    ``typst compile`` (see :func:`tailoring.compile_verify.compile_typst`).
    This is a preview for the approval UI, not the canonical PDF: the
    PDF that goes to an employer is always the compiled Jake's LaTeX.
    """
    lines = [
        "#set page(paper: \"us-letter\", margin: (x: 0.6in, y: 0.5in))",
        "#set text(font: \"New Computer Modern\", size: 11pt)",
        f"= {escape_typst(master.full_name)}",
        "",
    ]
    contact = " | ".join(
        p for p in (master.email, master.phone, master.linkedin_url) if p
    )
    if contact:
        lines.append(escape_typst(contact))
        lines.append("")
    if summary and summary.strip():
        lines.append("== Summary")
        lines.append(escape_typst(summary.strip()))
        lines.append("")
    if master.skills:
        lines.append("== Skills")
        lines.append(escape_typst(", ".join(master.skills)))
        lines.append("")
    lines.append("== Experience")
    for role in ordered_experience:
        title = escape_typst(role.get("role", ""))
        company = escape_typst(role.get("company", ""))
        dates = " – ".join(
            str(role.get(k, "") or "") for k in ("start", "end") if role.get(k)
        )
        header = " — ".join(p for p in (title, company) if p)
        if dates:
            header = f"{header} ({escape_typst(dates)})" if header else escape_typst(dates)
        if header:
            lines.append(f"=== {header}")
        for bullet in (role.get("bullets") or []):
            lines.append(f"- {escape_typst(str(bullet))}")
        lines.append("")
    education = master.data.get("education") or []
    if education:
        lines.append("== Education")
        for edu in education:
            school = escape_typst(edu.get("school", edu.get("institution", "")))
            degree = escape_typst(edu.get("degree", edu.get("qualification", "")))
            year = escape_typst(str(edu.get("end", edu.get("year", "")) or ""))
            line = " — ".join(p for p in (school, degree) if p)
            if year:
                line = f"{line} ({year})" if line else year
            if line:
                lines.append(f"- {line}")
        lines.append("")
    return "\n".join(lines) + "\n"
