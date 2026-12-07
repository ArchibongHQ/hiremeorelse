# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Test helpers: a fake LLM client (never a real provider) and a
shared master-resume fixture. No network calls anywhere in tests.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(
    0,
    str(Path.home() / "workspace" / "scratch" / "hiremeorelse-build" / "p0-foundation"),
)

from hiremeorelse.llm import LLMClient, LLMResponse  # noqa: E402

MASTER_DICT = {
    "full_name": "Ada Lovelace",
    "email": "ada@example.com",
    "phone": "+234 800 000 0000",
    "linkedin_url": "https://www.linkedin.com/in/adalovelace",
    "voice_sample": "I build things that work. Short sentences. No fuss.",
    "summary": "Software engineer with 5 years of experience building Python services.",
    "skills": ["Python", "PostgreSQL", "FastAPI", "Docker"],
    "experience": [
        {
            "company": "Analytical Engines Ltd",
            "role": "Software Engineer",
            "start": "2021",
            "end": "2026",
            "location": "Lagos, Nigeria",
            "bullets": [
                "Built Python services processing 10,000 requests daily.",
                "Led a team of 4 engineers to ship the billing API.",
                "Cut database query time by 40% with PostgreSQL indexes.",
            ],
        },
        {
            "company": "Difference Machines",
            "role": "Junior Developer",
            "start": "2019",
            "end": "2021",
            "location": "Remote",
            "bullets": [
                "Wrote tests covering 80% of the codebase.",
                "Automated deployments with Docker and shell scripts.",
            ],
        },
    ],
    "education": [
        {"school": "University of Lagos", "degree": "BSc Computer Science", "end": "2019"}
    ],
    "projects": [],
}

JD_TEXT = """Senior Python Engineer at Acme Corp

Requirements:
- 5+ years of Python experience
- PostgreSQL and FastAPI
- Docker

Nice to have:
- Kubernetes

We need a senior engineer to own our billing services and mentor juniors.
"""

JD_ANALYSIS_JSON = {
    "company": "Acme Corp",
    "role_title": "Senior Python Engineer",
    "required_skills": ["Python", "PostgreSQL", "FastAPI", "Docker"],
    "preferred_skills": ["Kubernetes"],
    "exact_keywords": ["Python", "PostgreSQL", "FastAPI", "Docker", "Kubernetes"],
    "seniority_signals": ["senior", "5+ years"],
    "must_appear_phrases": ["billing services"],
}

# The fake drafter inserts an UNSUPPORTED keyword (Kubernetes) into a
# bullet and invents a number (99%) — both must be caught downstream.
TAILOR_JSON = {
    "summary": "Senior Python engineer with 5 years of experience building billing services.",
    "bullets": [
        "Built Python services on Kubernetes processing 10,000 requests daily.",
        "Cut database query time by 40% with PostgreSQL indexes.",
        "Led a team of 4 engineers to ship the billing API.",
        "Improved uptime by 99% across all services.",
        "Wrote tests covering 80% of the codebase.",
        "Automated deployments with Docker and shell scripts.",
    ],
}

COVER_LETTER_JSON = {
    "paragraphs": [
        "I am applying for the Senior Python Engineer role at Acme Corp because your billing services work matches what I have built for five years.",
        "At Analytical Engines Ltd I built Python services processing 10,000 requests daily and led a team of 4 engineers to ship the billing API.",
        "I also cut database query time by 40% with PostgreSQL indexes, work your posting asks for directly.",
        "Thank you for considering my application. I would welcome the chance to discuss the role.",
    ]
}

REVIEW_PASS_JSON = {"verdict": "pass", "issues": []}
REVIEW_FAIL_JSON = {"verdict": "fail", "issues": ["keyword coverage is too low"]}


class FakeLLMClient(LLMClient):
    """Deterministic fake: dispatches on the task marker in the prompt."""

    provider = "fake"
    model = "fake-test-model"

    def __init__(self, review_json=None, fail_with=None):
        self.review_json = review_json if review_json is not None else REVIEW_PASS_JSON
        self.fail_with = fail_with  # exception instance to raise, or None
        self.calls = []

    def complete(self, prompt, *, purpose="", max_tokens=1024):
        self.calls.append(purpose)
        if self.fail_with is not None:
            raise self.fail_with
        if "[TASK: JD_ANALYSIS]" in prompt:
            text = json.dumps(JD_ANALYSIS_JSON)
        elif "[TASK: TAILOR_RESUME]" in prompt:
            text = json.dumps(TAILOR_JSON)
        elif "[TASK: COVER_LETTER]" in prompt:
            text = json.dumps(COVER_LETTER_JSON)
        elif "[TASK: REVIEW_DRAFT]" in prompt:
            text = json.dumps(self.review_json)
        else:
            text = "{}"
        return LLMResponse(text=text, model=self.model, provider=self.provider)
