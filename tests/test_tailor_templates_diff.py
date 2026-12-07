# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Tests: templates, tailoring, grounding, diff."""

import unittest

from helpers_p2 import JD_TEXT, MASTER_DICT, FakeLLMClient

from tailoring.diff import diff_resumes
from tailoring.jd_analysis import analyze_jd
from tailoring.master import MasterResumeError, master_from_latex_source, parse_master_resume
from tailoring.tailor import (
    bullet_relevance,
    grounding_audit,
    keyword_supported,
    reorder_experience,
    tailor_resume,
)
from tailoring.templates import (
    escape_latex,
    escape_typst,
    latex_to_text,
    render_cover_letter_latex,
    render_resume_latex,
)


def _master():
    return parse_master_resume(MASTER_DICT)


def _analysis():
    analysis, _ = analyze_jd(JD_TEXT, FakeLLMClient())
    return analysis


class TestMasterResume(unittest.TestCase):
    def test_parse_requires_name_and_email(self):
        with self.assertRaises(MasterResumeError):
            parse_master_resume({"email": "a@b.com"})
        with self.assertRaises(MasterResumeError):
            parse_master_resume({"full_name": "Ada"})

    def test_master_is_immutable_to_tailoring(self):
        master = _master()
        before = master.all_bullets()
        tailor_resume(master, _analysis(), JD_TEXT, FakeLLMClient())
        self.assertEqual(master.all_bullets(), before)

    def test_latex_source_input(self):
        master = master_from_latex_source(
            "\\begin{document}\nAda Lovelace\nada@example.com\n\\end{document}\n"
        )
        self.assertEqual(master.full_name, "Ada Lovelace")
        self.assertEqual(master.email, "ada@example.com")

    def test_latex_source_without_contact_fails(self):
        with self.assertRaises(MasterResumeError):
            master_from_latex_source("\\begin{document}\nNo Name Here\n\\end{document}\n")


class TestTemplates(unittest.TestCase):
    def test_name_first_line_and_plain_contact(self):
        latex = render_resume_latex(_master(), "Summary here.", _master().experience())
        text = latex_to_text(latex)
        first = [ln for ln in text.splitlines() if ln.strip()][0]
        self.assertEqual(first.strip(), "Ada Lovelace")
        self.assertIn("ada@example.com", text)
        self.assertIn("+234 800 000 0000", text)
        self.assertIn("https://www.linkedin.com/in/adalovelace", text)

    def test_glyphtounicode_present(self):
        latex = render_resume_latex(_master(), "S.", _master().experience())
        self.assertIn("\\input{glyphtounicode}", latex)
        self.assertIn("\\pdfgentounicode=1", latex)

    def test_no_icon_commands(self):
        latex = render_resume_latex(_master(), "S.", _master().experience())
        self.assertNotIn("faIcon", latex)
        self.assertNotIn("fontawesome", latex.lower())
        self.assertNotIn("marvosym", latex.split("\\begin{document}")[1])

    def test_complete_document_not_fragment(self):
        latex = render_resume_latex(_master(), "S.", _master().experience())
        self.assertTrue(latex.strip().startswith("\\documentclass"))
        self.assertTrue(latex.strip().endswith("\\end{document}"))

    def test_moderncv_gated_fallback_never_stock_classic(self):
        latex = render_resume_latex(
            _master(), "S.", _master().experience(), style="moderncv-gated"
        )
        self.assertNotIn("\\documentclass{moderncv}", latex)
        self.assertNotIn("faIcon", latex)
        text = latex_to_text(latex)
        first = [ln for ln in text.splitlines() if ln.strip()][0]
        self.assertEqual(first.strip(), "Ada Lovelace")

    def test_escape_latex(self):
        self.assertEqual(escape_latex("100% & co."), "100\\% \\& co.")

    def test_escape_typst_braces(self):
        # Gstack informational (7 Dec 2026): escape_typst() missed
        # { and }, so a brace in a name/company broke the Typst
        # preview compile (fail-visible, preview only).
        self.assertEqual(escape_typst("Ada {Lovelace}"), "Ada \\{Lovelace\\}")
        self.assertEqual(escape_typst("A * B # C"), "A \\* B \\# C")

    def test_cover_letter_paragraph_count_enforced(self):
        with self.assertRaises(ValueError):
            render_cover_letter_latex(_master(), ["one", "two"], "Acme", "Dev")


class TestTailoring(unittest.TestCase):
    def test_reorder_puts_most_relevant_first(self):
        master = _master()
        ordered = reorder_experience(master, _analysis())
        first_role = ordered[0]["bullets"]
        # "Built Python services..." matches required Python (+3) and
        # exact keyword Python (+2); the PostgreSQL bullet ties at 5
        # and keeps master order behind it; the billing-API bullet
        # matches no JD skill token and drops last.
        self.assertEqual(
            first_role[0], "Built Python services processing 10,000 requests daily."
        )
        self.assertEqual(
            first_role[1], "Cut database query time by 40% with PostgreSQL indexes."
        )
        self.assertEqual(
            first_role[2], "Led a team of 4 engineers to ship the billing API."
        )

    def test_keyword_supported_only_where_master_supports(self):
        master = _master()
        self.assertTrue(keyword_supported("Python", master))
        self.assertTrue(keyword_supported("PostgreSQL", master))
        self.assertFalse(keyword_supported("Kubernetes", master))
        self.assertFalse(keyword_supported("Rust", master))

    def test_unsupported_keyword_stripped_not_stuffed(self):
        tailored = tailor_resume(_master(), _analysis(), JD_TEXT, FakeLLMClient())
        self.assertNotIn("Kubernetes", tailored.latex)
        self.assertIn("Kubernetes", tailored.keywords_dropped_unsupported)

    def test_supported_keywords_covered(self):
        tailored = tailor_resume(_master(), _analysis(), JD_TEXT, FakeLLMClient())
        self.assertEqual(tailored.keyword_coverage_pct, 100.0)
        for kw in ("Python", "PostgreSQL", "FastAPI", "Docker"):
            self.assertIn(kw, tailored.keywords_used)

    def test_invented_number_rejected_by_grounding(self):
        master = _master()
        issues = grounding_audit(master, ["Improved uptime by 99% across all services."])
        self.assertEqual(len(issues), 1)
        self.assertIn("99%", issues[0].detail)

    def test_invented_claim_rejected_by_grounding(self):
        master = _master()
        issues = grounding_audit(master, ["Won the Nobel Prize for quantum baking."])
        self.assertEqual(len(issues), 1)

    def test_true_bullet_passes_grounding(self):
        master = _master()
        issues = grounding_audit(
            master, ["Built Python services processing 10,000 requests daily."]
        )
        self.assertEqual(issues, [])

    def test_model_invented_bullet_replaced_not_shipped(self):
        tailored = tailor_resume(_master(), _analysis(), JD_TEXT, FakeLLMClient())
        self.assertNotIn("99%", tailored.latex)
        self.assertEqual(tailored.grounding_issues, [])

    def test_deterministic_tailoring_without_client(self):
        tailored = tailor_resume(_master(), _analysis(), JD_TEXT, client=None)
        self.assertFalse(tailored.llm_used)
        self.assertIn("Ada Lovelace", tailored.latex)
        self.assertNotIn("Kubernetes", tailored.latex)

    def test_bullet_relevance_scores_required_above_preferred(self):
        analysis = _analysis()
        req = bullet_relevance("Built Python services.", analysis)
        pref = bullet_relevance("Used Kubernetes clusters.", analysis)
        self.assertGreater(req, pref)


class TestDiff(unittest.TestCase):
    def test_diff_reports_moves_and_summary_change(self):
        master = _master()
        tailored = tailor_resume(master, _analysis(), JD_TEXT, FakeLLMClient())
        diff = diff_resumes(
            master, tailored.ordered_experience, tailored.summary,
            keyword_coverage_pct=tailored.keyword_coverage_pct,
        )
        d = diff.to_dict()
        self.assertTrue(d["summary_changed"])
        self.assertGreater(len(d["moved"]), 0)
        self.assertEqual(d["counts"]["removed"], 0)
        self.assertEqual(d["keyword_coverage_pct"], 100.0)

    def test_diff_detects_modified_bullet(self):
        master = _master()
        tailored_exp = master.experience()
        tailored_exp[0]["bullets"] = [
            "Built Python services processing 10,000 requests every day."
        ] + tailored_exp[0]["bullets"][1:]
        diff = diff_resumes(master, tailored_exp, master.summary)
        self.assertEqual(len(diff.modified), 1)
        self.assertIn("daily", diff.modified[0].detail)

    def test_identical_diff_is_empty(self):
        master = _master()
        diff = diff_resumes(master, master.experience(), master.summary)
        d = diff.to_dict()
        self.assertEqual(d["counts"], {"added": 0, "removed": 0, "moved": 0, "modified": 0})
        self.assertFalse(d["summary_changed"])


if __name__ == "__main__":
    unittest.main()
