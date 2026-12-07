# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 1 Discovery + Phase 2 Tailoring. AGPL-3.0.
"""Tests: real ONNX embeddings + LanceDB, and real LaTeX/Typst compiles.

The vector tests need the optional ``vector`` extra
(``pip install hiremeorelse[vector]``) and the downloaded MiniLM model;
they skip with a clear message when either is missing, and never pass
on a fake embedding — the semantic-signal test can only pass when the
vectors carry real meaning. The compile tests need a real compiler on
the host (pdflatex/tectonic/typst); they skip otherwise, and the
missing-tool path stays covered by mocked tests in
test_reviewer_compile_pipeline.py.
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers_p2 import MASTER_DICT

from discovery import embeddings, vector_store
from discovery.ranking import cosine, hash_embedding, score
from discovery.models import JobPosting, UserProfile
from tailoring.compile_verify import (
    assert_text_layer,
    assertions_pass,
    compile_latex,
    compile_typst,
    verify_pdf,
)
from tailoring.master import parse_master_resume
from tailoring.templates import render_resume_latex, render_resume_typst

VECTOR_OK, VECTOR_WHY = embeddings.embedding_available()
STORE_OK, STORE_WHY = vector_store.vector_store_available()
LATEX_OK = bool(shutil.which("pdflatex") or shutil.which("tectonic"))
TYPST_OK = bool(shutil.which("typst"))


def _posting():
    return JobPosting(
        id="lead-1", title="Senior Python Engineer",
        description=("We need a senior Python engineer to build FastAPI services "
                     "with PostgreSQL and Docker in Lagos. Python, FastAPI, "
                     "PostgreSQL, Docker, AWS."),
        location="Lagos, Nigeria", work_mode="hybrid",
        company="Acme Corp", url="https://example.com/jobs/1",
        source="greenhouse",
    )


def _profile():
    return UserProfile(
        role_keywords=["python engineer"],
        skills=["python", "fastapi", "postgresql", "docker"],
        seniority="senior", locations=["lagos"], work_modes=["hybrid"],
    )


@unittest.skipUnless(VECTOR_OK, f"real embedder unavailable: {VECTOR_WHY}")
class TestRealEmbeddings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.embedder = embeddings.load_embedder()

    def test_vectors_are_384_dim_and_normalised(self):
        vec = self.embedder.embed("Senior Python engineer with FastAPI experience.")
        self.assertEqual(len(vec), 384)
        norm = sum(v * v for v in vec) ** 0.5
        self.assertAlmostEqual(norm, 1.0, places=5)

    def test_embedding_is_deterministic(self):
        text = "Senior Python engineer with FastAPI experience."
        self.assertEqual(self.embedder.embed(text), self.embedder.embed(text))

    def test_empty_text_embeds_to_zero_vector(self):
        self.assertEqual(self.embedder.embed("   "), [0.0] * 384)

    def test_vectors_carry_real_semantic_signal(self):
        resume = "Senior Python engineer, FastAPI, PostgreSQL, Docker, AWS."
        close_jd = "Python developer building FastAPI services with PostgreSQL."
        far_jd = "French pastry chef wanted for a bakery in Paris, croissants."
        close = cosine(self.embedder.embed(resume), self.embedder.embed(close_jd))
        far = cosine(self.embedder.embed(resume), self.embedder.embed(far_jd))
        # A hash fallback cannot see meaning: both pairs would score
        # near-identically. The real model must separate them clearly.
        self.assertGreater(close, 0.5)
        self.assertGreater(close - far, 0.3)

    def test_vectors_differ_from_hash_fallback(self):
        text = "Senior Python engineer, FastAPI, PostgreSQL, Docker, AWS."
        real = self.embedder.embed(text)
        hashed = hash_embedding(text)
        self.assertLess(cosine(real, hashed), 0.5)

    def test_ranking_reports_embedding_backend(self):
        result = score(_posting(), _profile(), resume_text="Senior Python engineer, FastAPI.",
                       embed=self.embedder)
        self.assertEqual(result.semantic_backend, "embedding")
        self.assertGreater(result.dimensions["semantic"], 0.0)


class TestEmbeddingAvailabilityHonest(unittest.TestCase):
    def test_missing_model_dir_reports_why(self):
        # Deps present (mocked imports) but the model dir empty: the
        # check must reach the model-files branch and name them.
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {
                "onnxruntime": mock.MagicMock(),
                "transformers": mock.MagicMock(),
            }), mock.patch.dict(os.environ, {"HIREMEORELSE_MODEL_DIR": tmp}):
                ok, why = embeddings.embedding_available()
                self.assertFalse(ok)
                self.assertIn("model files missing", why)

    def test_load_embedder_without_model_raises_not_fakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"HIREMEORELSE_MODEL_DIR": tmp}):
                with self.assertRaises(RuntimeError):
                    embeddings.load_embedder(tmp)

    def test_missing_lancedb_reports_honestly(self):
        with mock.patch.dict(sys.modules, {"lancedb": None}):
            ok, why = vector_store.vector_store_available()
            self.assertFalse(ok)
            self.assertIn("lancedb", why)
            with self.assertRaises(RuntimeError):
                vector_store.VectorStore(path="/tmp/never-created.lancedb")


class TestSqlLiteral(unittest.TestCase):
    def test_plain_value_quoted(self):
        self.assertEqual(vector_store._sql_literal("lead-py"), "'lead-py'")

    def test_single_quote_doubled(self):
        # Gstack informational (7 Dec 2026): get() interpolated
        # lead_id straight into the LanceDB SQL filter, so a quote
        # broke or altered the predicate. Quotes are doubled now.
        self.assertEqual(vector_store._sql_literal("lead-o'brien"),
                         "'lead-o''brien'")
        self.assertEqual(vector_store._sql_literal("a''b"), "'a''''b'")


@unittest.skipUnless(
    VECTOR_OK and STORE_OK,
    f"vector store unavailable: {STORE_WHY or VECTOR_WHY}",
)
class TestLanceDBRoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = vector_store.VectorStore(
            path=str(Path(self.tmp.name) / "vectors.lancedb"))
        self.embedder = embeddings.load_embedder()

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_search_count_get_upsert(self):
        leads = [
            ("lead-py", "Senior Python Engineer, FastAPI, PostgreSQL, Docker."),
            ("lead-chef", "French pastry chef, bakery, croissants, Paris."),
            ("lead-java", "Java engineer, Spring Boot, Kafka, microservices."),
        ]
        for lead_id, text in leads:
            self.store.add(lead_id, text, self.embedder.embed(text))
        self.assertEqual(self.store.count(), 3)

        query = self.embedder.embed("Python developer, FastAPI services, PostgreSQL.")
        hits = self.store.search(query, limit=3)
        self.assertEqual(len(hits), 3)
        # The Python lead must rank first; distances ascend.
        self.assertEqual(hits[0]["lead_id"], "lead-py")
        dists = [h["_distance"] for h in hits]
        self.assertEqual(dists, sorted(dists))

        row = self.store.get("lead-chef")
        self.assertIsNotNone(row)
        self.assertIn("pastry", row["text"])

        # Gstack informational (7 Dec 2026): a quote in lead_id used
        # to break the SQL filter in get(); the round trip must work.
        self.store.add("lead-o'brien", "Irish chef, Dublin, pastries.",
                       self.embedder.embed("Irish chef, Dublin."))
        row = self.store.get("lead-o'brien")
        self.assertIsNotNone(row)
        self.assertIn("Irish", row["text"])

        # Upsert: same lead id replaces, does not duplicate.
        self.store.add("lead-py", "Senior Python Engineer, FastAPI.",
                       self.embedder.embed("Senior Python Engineer, FastAPI."))
        self.assertEqual(self.store.count(), 3)

    def test_wrong_dim_vector_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add("lead-x", "text", [0.0] * 128)
        with self.assertRaises(ValueError):
            self.store.search([0.0] * 128)


@unittest.skipUnless(LATEX_OK, "no LaTeX compiler (pdflatex/tectonic) on this host")
class TestRealLatexCompile(unittest.TestCase):
    def test_minimal_document_compiles(self):
        result = compile_latex("\\documentclass{article}\\begin{document}Hi\\end{document}")
        self.assertTrue(result.success, result.reason or result.log)
        self.assertIn(result.tool, ("pdflatex", "tectonic"))
        self.assertTrue(Path(result.pdf_path).exists())

    def test_jakes_resume_compiles_and_gate_passes(self):
        master = parse_master_resume(MASTER_DICT)
        latex = render_resume_latex(master, master.summary, master.experience())
        result = compile_latex(latex, basename="resume")
        self.assertTrue(result.success, result.reason or result.log[-2000:])
        self.assertTrue(Path(result.pdf_path).exists())
        assertions, text = verify_pdf(
            result.pdf_path, name=master.full_name, email=master.email,
            phone=master.phone, linkedin_url=master.linkedin_url,
            sections=["Summary", "Skills", "Experience"],
            date_ranges=[(r["start"], r["end"]) for r in master.experience()],
        )
        # The gate, over real pdftotext output: name first, clean
        # contact in order, dates as ranges, no soft hyphens.
        failed = [a for a in assertions if not a.passed]
        self.assertTrue(assertions_pass(assertions),
                        f"failed assertions: {[vars(a) for a in failed]}\n{text[:800]}")
        self.assertTrue(text.splitlines()[0].strip().startswith("Ada Lovelace"))

    def test_dates_detached_fail_the_gate(self):
        text = "Ada Lovelace\nada@example.com\nSoftware Engineer 2021 2026\n"
        assertions = assert_text_layer(
            text, name="Ada Lovelace", email="ada@example.com",
            date_ranges=[("2021", "2026")],
        )
        self.assertTrue(any(a.name == "dates_as_ranges" and not a.passed
                            for a in assertions))

    def test_dates_as_range_pass_the_gate(self):
        text = "Ada Lovelace\nada@example.com\nSoftware Engineer 2021 – 2026\n"
        assertions = assert_text_layer(
            text, name="Ada Lovelace", email="ada@example.com",
            date_ranges=[("2021", "2026")],
        )
        self.assertTrue(all(a.passed for a in assertions))

    def test_compile_rejects_write18(self):
        result = compile_latex(
            "\\documentclass{article}\\begin{document}\\write18{echo pwned}\\end{document}")
        self.assertFalse(result.success)
        self.assertIn("write18", result.reason)

    def test_compile_rejects_bad_basename(self):
        result = compile_latex("hello", basename="../../evil")
        self.assertFalse(result.success)
        self.assertIn("invalid basename", result.reason)


@unittest.skipUnless(TYPST_OK, "typst not on this host")
class TestTypstPreview(unittest.TestCase):
    def test_typst_preview_compiles_and_name_is_first(self):
        master = parse_master_resume(MASTER_DICT)
        source = render_resume_typst(master, master.summary, master.experience())
        result = compile_typst(source)
        self.assertTrue(result.success, result.reason or result.log)
        self.assertEqual(result.tool, "typst")
        self.assertTrue(Path(result.pdf_path).exists())
        assertions, text = verify_pdf(
            result.pdf_path, name=master.full_name, email=master.email,
            phone=master.phone, linkedin_url=master.linkedin_url,
            sections=["Summary", "Skills", "Experience"],
            date_ranges=[(r["start"], r["end"]) for r in master.experience()],
        )
        failed = [a for a in assertions if not a.passed]
        self.assertTrue(assertions_pass(assertions),
                        f"failed assertions: {[vars(a) for a in failed]}\n{text[:800]}")

    def test_compile_typst_without_tool_reports_missing(self):
        with mock.patch("tailoring.compile_verify.shutil.which", return_value=None):
            result = compile_typst("= Hi")
            self.assertFalse(result.success)
            self.assertEqual(result.tool, "none")


if __name__ == "__main__":
    unittest.main()
