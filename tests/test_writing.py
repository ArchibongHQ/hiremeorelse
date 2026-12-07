# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Tests: STE-pragmatic lint + humanizer pass."""

import unittest

from tailoring.writing import humanize_text, lint_latex, lint_text


class TestSTELint(unittest.TestCase):
    def test_clean_sentence_passes(self):
        result = lint_text("I built Python services. I led a team of four engineers.")
        self.assertTrue(result.passed)

    def test_long_sentence_flagged(self):
        sentence = " ".join(["word"] * 26) + "."
        result = lint_text(sentence)
        self.assertEqual(len(result.by_rule("sentence_length")), 1)

    def test_25_words_is_allowed(self):
        sentence = " ".join(["word"] * 25) + "."
        result = lint_text(sentence)
        self.assertEqual(result.by_rule("sentence_length"), [])

    def test_passive_voice_flagged(self):
        result = lint_text("The billing API was built by my team.")
        self.assertEqual(len(result.by_rule("passive_voice")), 1)

    def test_active_voice_passes(self):
        result = lint_text("My team built the billing API.")
        self.assertEqual(result.by_rule("passive_voice"), [])

    def test_filler_and_hedge_flagged(self):
        result = lint_text("I really just built a very good system, perhaps the best.")
        self.assertTrue(result.by_rule("filler"))
        self.assertTrue(result.by_rule("hedge"))

    def test_technical_noun_exemption(self):
        # "managed services" is a domain term, not filler.
        result = lint_text("I ran managed services for three banks.")
        self.assertEqual(result.by_rule("filler"), [])

    def test_two_ideas_flagged(self):
        result = lint_text(
            "I built the API, and I ran the migration, while I trained the team."
        )
        self.assertTrue(result.by_rule("two_ideas"))

    def test_lint_latex_strips_commands(self):
        latex = (
            "\\begin{document}\nAda Lovelace\n"
            "\\section{Summary}\nI built Python services.\n\\end{document}\n"
        )
        result = lint_latex(latex)
        self.assertTrue(result.passed)

    def test_output_never_labelled_ste_compliant(self):
        # The lint result carries no "STE100-compliant" label anywhere.
        result = lint_text("I built Python services.")
        self.assertNotIn("STE100", str(vars(result)))


class TestHumanizer(unittest.TestCase):
    def test_runup_removed_on_one_sighting(self):
        result = humanize_text("Here is the thing: I built the billing API.")
        self.assertFalse(result.rewritten.lower().startswith("here is the thing"))
        self.assertIn("I built the billing API", result.rewritten)
        self.assertTrue(any(t.pattern == 4 and t.action == "fixed" for t in result.tells))

    def test_not_x_but_y_flagged(self):
        result = humanize_text("It is not just a job, it is a mission.")
        self.assertTrue(any(t.pattern == 1 for t in result.tells))

    def test_overused_ai_words_replaced(self):
        result = humanize_text("I delved into the crucial problem.")
        self.assertNotIn("delved", result.rewritten)
        self.assertNotIn("crucial", result.rewritten)
        self.assertTrue(any(t.pattern == 12 for t in result.tells))

    def test_chatbot_residue_removed(self):
        result = humanize_text("Of course, I built the billing API.")
        self.assertFalse(result.rewritten.lower().startswith("of course"))
        self.assertTrue(any(t.pattern == 22 for t in result.tells))

    def test_dashes_replaced_but_date_ranges_kept(self):
        result = humanize_text("I worked there 2021–2024 — and I shipped the API.")
        self.assertIn("2021–2024", result.rewritten)
        self.assertNotIn("—", result.rewritten)

    def test_voice_sample_overrides_patterns(self):
        # The user's own sample uses "crucial"; the pattern leaves it alone.
        result = humanize_text(
            "This was a crucial fix.", voice_sample="Every crucial fix ships on Friday."
        )
        self.assertIn("crucial", result.rewritten)
        self.assertTrue(
            any(t.pattern == 12 and t.action == "kept (voice sample)" for t in result.tells)
        )

    def test_voice_sample_dash_rate_keeps_dashes(self):
        sample = "I ship — fast — and I test — always — before release."
        result = humanize_text("I built the API — and shipped it.", voice_sample=sample)
        self.assertIn("—", result.rewritten)

    def test_no_detail_invented(self):
        text = "I built the billing API."
        result = humanize_text(text)
        self.assertEqual(result.rewritten, text)
        self.assertEqual(result.tells, [])

    def test_facts_preserved(self):
        text = "I cut query time by 40% with PostgreSQL indexes in 2023."
        result = humanize_text(text)
        self.assertIn("40%", result.rewritten)
        self.assertIn("PostgreSQL", result.rewritten)
        self.assertIn("2023", result.rewritten)

    def test_curly_quotes_straightened(self):
        result = humanize_text("She called it \u201cthe fix\u201d.")
        self.assertIn('"the fix"', result.rewritten)

    def test_no_detector_promise_in_output(self):
        result = humanize_text("I built the billing API.")
        combined = result.rewritten + str(result.tells)
        self.assertNotIn("AI detector", combined)
        self.assertNotIn("passes", combined)


if __name__ == "__main__":
    unittest.main()
