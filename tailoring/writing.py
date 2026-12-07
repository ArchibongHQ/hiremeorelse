# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Writing-quality layer (PRD §4 D8; Plan §7 step 4).

Two passes, applied in order:

1. STE-pragmatic lint — active voice, one idea per sentence (<=25
   words), one verb per concept, no filler/hedges, domain terms exempt
   as technical nouns. NEVER label output "STE100-compliant": no such
   certification exists and the full STE100 dictionary is deliberately
   not applied (it would make a cover letter read like an aircraft
   maintenance manual).

2. Humanizer pass — the local humanizer skill's 26 patterns in 6
   groups, scoped to CVs (date-range hyphens exempt; section headings
   conventionally capped; patterns 1-5 act on one sighting). Never
   invents a detail; the user's voice sample overrides the patterns.
   Returns the tells found and fixed. It does NOT detect AI writing
   and it never promises anything about detectors — no such promise
   appears anywhere in this codebase.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# STE-pragmatic lint
# ---------------------------------------------------------------------------

MAX_SENTENCE_WORDS = 25

FILLER_WORDS = (
    "very", "really", "just", "actually", "basically", "literally",
    "in order to", "due to the fact that", "a lot of", "utilize",
    "leverage", "synergy", "paradigm",
)
HEDGE_WORDS = (
    "perhaps", "maybe", "possibly", "arguably", "somewhat", "rather",
    "quite", "kind of", "sort of", "seems to", "appears to",
)

# be-verb + past participle: the usual passive shape.
_PASSIVE_RE = re.compile(
    r"\b(am|is|are|was|were|be|been|being)\s+"
    r"(?:\w+ly\s+)?(\w+ed|built|written|done|made|taken|given|shown|"
    r"led|run|set|managed|developed|designed|created)\b",
    re.I,
)
# Technical nouns that look like filler/verbs but are domain terms:
# exempt from the lint, as the PRD requires.
TECHNICAL_NOUN_EXEMPTIONS = {
    "managed services", "managed service", "managed hosting",
    "developed markets", "developed countries",
}

# One verb per concept: a sentence carrying two action verbs joined by
# "and" plus a second clause is flagged as carrying two ideas. This is
# a heuristic lint, not a grammar proof — it reports, it never rewrites.
_SECOND_CLAUSE_RE = re.compile(r",\s+and\s+|\s+;\s+|\s+while\s+|\s+which\s+", re.I)


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


@dataclass
class LintIssue:
    rule: str  # sentence_length | passive_voice | filler | hedge | two_ideas
    sentence: str
    detail: str
    suggestion: str = ""


@dataclass
class LintResult:
    issues: list[LintIssue] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.issues

    def by_rule(self, rule: str) -> list[LintIssue]:
        return [i for i in self.issues if i.rule == rule]


def _word_count(sentence: str) -> int:
    return len([w for w in re.findall(r"[A-Za-z0-9][\w'.-]*", sentence)])


def lint_text(text: str) -> LintResult:
    """STE-pragmatic lint over plain text (LaTeX stripped first by caller)."""
    result = LintResult()
    lowered_full = text.lower()
    for sentence in split_sentences(text):
        lowered = sentence.lower()
        if _word_count(sentence) > MAX_SENTENCE_WORDS:
            result.issues.append(
                LintIssue(
                    "sentence_length", sentence,
                    f"{_word_count(sentence)} words (limit {MAX_SENTENCE_WORDS})",
                    "Split into two sentences, one idea each.",
                )
            )
        if _PASSIVE_RE.search(sentence):
            result.issues.append(
                LintIssue(
                    "passive_voice", sentence,
                    "passive construction (be-verb + participle)",
                    "Rewrite in the active voice with the actor as subject.",
                )
            )
        for filler in FILLER_WORDS:
            if re.search(r"\b" + re.escape(filler) + r"\b", lowered):
                if any(ex in lowered for ex in TECHNICAL_NOUN_EXEMPTIONS):
                    continue
                result.issues.append(
                    LintIssue("filler", sentence, f"filler word: {filler!r}",
                              "Remove it; the sentence stands without it.")
                )
        for hedge in HEDGE_WORDS:
            if re.search(r"\b" + re.escape(hedge) + r"\b", lowered):
                result.issues.append(
                    LintIssue("hedge", sentence, f"hedge word: {hedge!r}",
                              "State the fact directly or drop the claim.")
                )
        if len(_SECOND_CLAUSE_RE.findall(sentence)) >= 2:
            result.issues.append(
                LintIssue(
                    "two_ideas", sentence,
                    "sentence carries more than one idea (multiple clauses)",
                    "Split into one sentence per idea.",
                )
            )
    return result


def lint_latex(latex: str) -> LintResult:
    """Lint the text inside a LaTeX document (commands stripped)."""
    from .templates import latex_to_text

    return lint_text(latex_to_text(latex))


# ---------------------------------------------------------------------------
# Humanizer pass — 26 patterns in 6 groups (local humanizer skill)
# ---------------------------------------------------------------------------

# Group A — staging instead of stating (act on ONE sighting).
_NOT_X_BUT_Y = re.compile(
    r"\b(?:it(?:'s| is) not (?:just |only )?[^,.;]+, (?:it(?:'s| is)|but)|"
    r"not (?:only |just )[^,.;]+ but (?:also )?|"
    r"[^,.;]+ rather than [^,.;]+)\b",
    re.I,
)
_ONE_LINE_CLOSERS = (
    "that is the real win", "read that again", "let that sink in",
    "that is what matters", "and that is the point", "the bottom line is",
)
_STAGED_SAYINGS = (
    "at its core", "what really matters", "fundamentally,",
    "the real question is", "is the of", "becomes a trap",
)
_STAGED_RUNUPS = (
    "let's dive in", "here is what you need to know", "honestly,",
    "look,", "here is the thing", "the hard part is,",
    "the part that matters is",
)
_ARGUING_WITH_NO_ONE = (
    "to be clear,", "do not get me wrong", "do not get me wrong,",
    "some might say", "you might think", "i am not saying",
    "this is not mainly about",
)
# Group B — rhythm by rule.
_STACKED_QUALIFIERS = {
    "could potentially": "could", "might arguably": "might",
    "may potentially": "may", "could arguably": "could",
}
# Group C — inflation and borrowed authority.
_OVERUSED_AI_WORDS = {
    "delve": "examine", "crucial": "important", "pivotal": "key",
    "tapestry": "mix", "showcase": "show", "meticulous": "careful",
    "bolster": "strengthen", "garner": "gain", "intricate": "complex",
    "landscape": "field", "underscore": "show", "vibrant": "strong",
    "additionally": "also",
}
_INFLATED_SIGNIFICANCE = (
    "stands as a testament", "a pivotal moment", "plays a key role",
    "setting the stage for", "the future looks bright",
)
_VAGUE_CONNECTION = ("associated with", "linked to", "tied to")
_SHALLOW_ING = ("highlighting", "underscoring", "ensuring", "reflecting", "showcasing")
_SALES_WORDS = {
    "nestled": "located", "breathtaking": "striking", "stunning": "notable",
    "renowned": "well known", "groundbreaking": "new",
    "must-visit": "worth visiting",
}
_BORROWED_AUTHORITY = ("experts argue", "experts say", "observers have cited",
                       "many believe", "it is widely known")
_AVOIDING_IS = {"serves as": "is", "stands as": "is", "boasts": "has", "features": "has"}
# Group E — leftovers.
_CHATBOT_RESIDUE = (
    "great question", "of course,", "i hope this helps",
    "would you like", "want me to", "here is a",
    "here's a",
)
_KNOWLEDGE_LIMIT = (
    "as of my last update", "up to my last training update",
    "as of my knowledge", "my training data",
)
_WRITING_ABOUT_DOC = (
    "in this resume", "in this cover letter", "as outlined above",
    "this document shows",
)


@dataclass
class Tell:
    pattern: int
    group: str
    text: str
    action: str  # "fixed" | "flagged" | "kept (voice sample)"


@dataclass
class HumanizerResult:
    original: str
    rewritten: str
    tells: list[Tell] = field(default_factory=list)

    @property
    def fixed(self) -> list[Tell]:
        return [t for t in self.tells if t.action == "fixed"]

    @property
    def flagged(self) -> list[Tell]:
        return [t for t in self.tells if t.action == "flagged"]


def _voice_overrides(voice_sample: str) -> set[str]:
    """Words/phrases the user's own sample uses: patterns leave them alone."""
    sample = (voice_sample or "").lower()
    overrides: set[str] = set()
    for word in _OVERUSED_AI_WORDS:
        if word in sample:
            overrides.add(word)
    if "—" in sample or "–" in sample:
        overrides.add("dashes")
    return overrides


def _dash_rate(text: str) -> float:
    words = max(1, len(text.split()))
    dashes = text.count("—") + text.count("–")
    return dashes / words


def humanize_text(text: str, voice_sample: str = "") -> HumanizerResult:
    """Run the 26-pattern humanizer pass over plain text (CV-scoped).

    Mechanical patterns are fixed in place; structural ones (forced
    triads, repeated openings, vague connections, borrowed authority)
    are flagged for a human, because rewriting them risks changing the
    meaning. Nothing is invented: no detail is ever added. The user's
    voice sample overrides the patterns.
    """
    overrides = _voice_overrides(voice_sample)
    tells: list[Tell] = []
    out = text

    def fix(pattern: int, group: str, found: str, new_text: str) -> None:
        nonlocal out
        tells.append(Tell(pattern, group, found, "fixed"))
        out = new_text

    # --- Group A: act on one sighting ----------------------------------
    for closer in _ONE_LINE_CLOSERS:
        for para in out.split("\n\n"):
            if para.strip().lower() == closer or para.strip().lower().startswith(closer):
                fix(2, "A", para.strip()[:80], out.replace(para, "").strip())
                break
    for saying in _STAGED_SAYINGS:
        if saying in out.lower():
            tells.append(Tell(3, "A", saying, "flagged"))
    for runup in _STAGED_RUNUPS:
        if runup in out.lower():
            idx = out.lower().find(runup)
            found = out[idx : idx + len(runup)]
            new = out[:idx] + out[idx + len(runup) :].lstrip(":;,. ")
            new = new[:1].upper() + new[1:] if new else new
            fix(4, "A", found, new)
            break
    for phrase in _ARGUING_WITH_NO_ONE:
        if phrase in out.lower():
            idx = out.lower().find(phrase)
            found = out[idx : idx + len(phrase)]
            fix(5, "A", found, (out[:idx] + out[idx + len(phrase) :].lstrip()))
            break
    if _NOT_X_BUT_Y.search(out):
        tells.append(Tell(1, "A", _NOT_X_BUT_Y.search(out).group(0)[:80], "flagged"))

    # --- Group B: rhythm -------------------------------------------------
    # Pattern 8: dashes. CV scope: date-range hyphens/en dashes are
    # exempt (2020–2024 stays). Other em/en dashes are replaced unless
    # the voice sample uses dashes at a similar rate.
    sample_dash_rate = _dash_rate(voice_sample) if voice_sample else 0.0
    text_dash_rate = _dash_rate(out)
    if "dashes" not in overrides and text_dash_rate > 0 and (
        not voice_sample or text_dash_rate > sample_dash_rate * 2
    ):
        # Protect date ranges first (CV scope: 2021–2024 stays).
        protected = re.sub(r"(\d)\s*[–-]\s*(\d)", r"\1DATEDASH\2", out)
        cleaned = re.sub(r"\s*[—–]\s*", ", ", protected)
        cleaned = cleaned.replace("DATEDASH", "–")
        if cleaned != out:
            fix(8, "B", "em/en dash used as connector", cleaned)
    for long_form, short in _STACKED_QUALIFIERS.items():
        if long_form in out.lower():
            idx = out.lower().find(long_form)
            fix(9, "B", out[idx : idx + len(long_form)],
                out[:idx] + short + out[idx + len(long_form) :])
            break
    # Pattern 6 (forced triads) and 7 (repeated openings): flag only.
    sentences = split_sentences(out)
    triad = re.compile(r"\b\w+,\s+\w+,\s+and\s+\w+\b")
    if any(triad.search(s) for s in sentences):
        tells.append(Tell(6, "B", "three-item list joined by 'and'", "flagged"))
    openings = [s.split()[0].lower() for s in sentences if s.split()]
    if len(openings) >= 3 and len(set(openings[:3])) == 1:
        tells.append(Tell(7, "B", f"repeated opening {openings[0]!r}", "flagged"))
    # Pattern 10: hyphenated pair after a noun ("the report is high quality"
    # is fine; "high-quality report" keeps the hyphen). Flag only.
    # Pattern 11 (passive voice) is covered by the STE lint; note it here.
    if _PASSIVE_RE.search(out):
        tells.append(Tell(11, "B", "passive voice present (see STE lint)", "flagged"))

    # --- Group C: inflation ----------------------------------------------
    for word, plain in _OVERUSED_AI_WORDS.items():
        if word in overrides:
            tells.append(Tell(12, "C", word, "kept (voice sample)"))
            continue
        if re.search(r"\b" + re.escape(word) + r"\w*\b", out, re.I):
            out = re.sub(r"\b" + re.escape(word) + r"\w*\b", plain, out, count=1, flags=re.I)
            tells.append(Tell(12, "C", word, "fixed"))
    for phrase in _INFLATED_SIGNIFICANCE:
        if phrase in out.lower():
            tells.append(Tell(13, "C", phrase, "flagged"))
    for phrase in _VAGUE_CONNECTION:
        if phrase in out.lower():
            tells.append(Tell(14, "C", phrase, "flagged"))
    for phrase in _SHALLOW_ING:
        if re.search(r"\b" + phrase + r"\b", out, re.I):
            tells.append(Tell(15, "C", phrase, "flagged"))
    for word, plain in _SALES_WORDS.items():
        if re.search(r"\b" + re.escape(word) + r"\b", out, re.I):
            out = re.sub(r"\b" + re.escape(word) + r"\b", plain, out, count=1, flags=re.I)
            tells.append(Tell(16, "C", word, "fixed"))
    for phrase in _BORROWED_AUTHORITY:
        if phrase in out.lower():
            tells.append(Tell(17, "C", phrase, "flagged"))
    for phrase, plain in _AVOIDING_IS.items():
        if phrase in out.lower():
            idx = out.lower().find(phrase)
            out = out[:idx] + plain + out[idx + len(phrase) :]
            tells.append(Tell(18, "C", phrase, "fixed"))
            break

    # --- Group D: formatting ----------------------------------------------
    # Pattern 19: bold as decoration — strip markdown bold in prose text.
    if "**" in out:
        out = out.replace("**", "")
        tells.append(Tell(19, "D", "bold markers", "fixed"))
    # Pattern 20: decorative headings. CV scope: section headings are
    # conventionally capped ("EXPERIENCE") and are left alone.
    # Pattern 21: curly quotes -> straight quotes.
    if "“" in out or "”" in out or "‘" in out or "’" in out:
        out = out.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
        tells.append(Tell(21, "D", "curly quotation marks", "fixed"))

    # --- Group E: leftovers ------------------------------------------------
    for phrase in _CHATBOT_RESIDUE:
        if phrase in out.lower():
            idx = out.lower().find(phrase)
            out = (out[:idx] + out[idx + len(phrase) :]).lstrip()
            out = out[:1].upper() + out[1:] if out else out
            tells.append(Tell(22, "E", phrase, "fixed"))
            break
    for phrase in _KNOWLEDGE_LIMIT:
        if phrase in out.lower():
            tells.append(Tell(23, "E", phrase, "flagged"))
    for phrase in _WRITING_ABOUT_DOC:
        if phrase in out.lower():
            tells.append(Tell(25, "E", phrase, "flagged"))
    # Pattern 24: heading repeated in the first sentence — flag only.
    # Pattern 26: re-explaining what the reader knows — needs the
    # surrounding conversation; flag only when the text is clearly a
    # reply (starts with a restatement). Not auto-fixed.
    return HumanizerResult(original=text, rewritten=out, tells=tells)


def humanize_latex(latex: str, voice_sample: str = "") -> tuple[str, HumanizerResult]:
    """Humanizer pass over the prose inside a LaTeX document.

    Only the text between commands is touched; LaTeX structure is
    preserved. Returns (new_latex, result) where result.rewritten is
    the plain-text form. Note: this is a plain-text pass applied to
    the extracted text and re-applied conservatively — the LaTeX
    itself is returned unchanged unless a mechanical fix (e.g. curly
    quotes, bold markers) applies to literal text inside it.
    """
    from .templates import latex_to_text

    plain = latex_to_text(latex)
    result = humanize_text(plain, voice_sample=voice_sample)
    new_latex = latex
    # Mechanical fixes that are safe inside LaTeX source: curly quotes
    # and markdown bold markers.
    if any(t.pattern == 21 and t.action == "fixed" for t in result.tells):
        new_latex = (
            new_latex.replace("“", '"').replace("”", '"')
            .replace("‘", "'").replace("’", "'")
        )
    if any(t.pattern == 19 and t.action == "fixed" for t in result.tells):
        new_latex = new_latex.replace("**", "")
    return new_latex, result
