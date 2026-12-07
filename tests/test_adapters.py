"""Tests for the Tier A adapters (discovery/*.py) against local
fixtures — no live network. Each adapter's ``parse`` is pure; the
``fetch`` path is tested with a stub http_get."""

import json
import unittest
from datetime import datetime, timezone

from discovery import (
    ashby, breezy, greenhouse, lever, personio, recruitee,
    smartrecruiters, workable, workday,
)

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def stub_bytes(payload: bytes):
    def stub(url, headers=None, data=None, method="GET"):
        return payload
    return stub


class TestGreenhouse(unittest.TestCase):
    def test_parse_uses_first_published(self):
        payload = {"jobs": [{
            "id": 1, "title": "Backend Engineer",
            "location": {"name": "Remote"},
            "absolute_url": "https://boards.greenhouse.io/stripe/jobs/1",
            "first_published": "2026-12-06T10:00:00-05:00",
            "updated_at": "2026-12-07T09:00:00-05:00",
            "content": "<p>Build things.</p>",
        }]}
        jobs = greenhouse.parse(payload, {"slug": "stripe", "company": "Stripe"})
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job.company, "Stripe")
        self.assertEqual(job.posted_at.day, 6)  # first_published, not updated_at
        self.assertEqual(job.source, "greenhouse")

    def test_fetch_with_stub(self):
        payload = json.dumps({"jobs": [{"id": 1, "title": "T",
                                        "location": {"name": "Remote"},
                                        "absolute_url": "https://x/1",
                                        "first_published": "2026-12-07T10:00:00Z"}]}).encode()
        jobs = greenhouse.fetch({"slug": "stripe", "company": "Stripe"},
                                http_get=stub_bytes(payload))
        self.assertEqual(len(jobs), 1)


class TestLever(unittest.TestCase):
    def test_parse_epoch_ms(self):
        payload = [{
            "id": "abc", "text": "Backend Engineer",
            "categories": {"location": "Remote", "commitment": "Full-time"},
            "workplaceType": "remote",
            "hostedUrl": "https://jobs.lever.co/spotify/abc",
            "createdAt": 1765090800000,
            "descriptionPlain": "Build things.",
        }]
        jobs = lever.parse(payload, {"slug": "spotify", "company": "Spotify"})
        self.assertEqual(jobs[0].posted_at.day, 7)
        self.assertEqual(jobs[0].work_mode, "remote")
        self.assertEqual(jobs[0].source, "lever")


class TestAshby(unittest.TestCase):
    def test_parse_date_only_flag(self):
        payload = {"jobs": [{
            "id": "1", "title": "ML Engineer", "companyName": "OpenAI",
            "location": "San Francisco", "workplaceType": "Onsite",
            "jobUrl": "https://jobs.ashbyhq.com/openai/1",
            "publishedAt": "2026-12-07",
            "descriptionPlain": "Train models.",
        }]}
        jobs = ashby.parse(payload, {"slug": "openai"})
        self.assertEqual(jobs[0].company, "OpenAI")
        self.assertTrue(jobs[0].date_only)
        self.assertEqual(jobs[0].posted_at.day, 7)

    def test_fetch_dotted_slug(self):
        # Ashby board slugs can contain dots (kraken.com, mistral.ai):
        # the slug is a path segment, not a hostname, so
        # validate_board_field allows dots for Ashby (allow_dot=True) —
        # a dot in a path segment cannot break out of the host. (An
        # earlier adapter-fix note wrongly claimed no validator exists;
        # the validator is discovery/http_client.py::validate_board_field,
        # and this test failed on it until the allow_dot fix landed.)
        payload = json.dumps({"jobs": [{
            "id": "1", "title": "Engineer", "companyName": "Kraken",
            "location": "Remote", "workplaceType": "Remote",
            "jobUrl": "https://jobs.ashbyhq.com/kraken.com/1",
            "publishedAt": "2026-12-07",
            "descriptionPlain": "Build things.",
        }]}).encode()
        seen = {}

        def stub(url, headers=None, data=None, method="GET"):
            seen["url"] = url
            return payload

        jobs = ashby.fetch({"slug": "kraken.com", "company": "Kraken"},
                           http_get=stub)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].company, "Kraken")
        self.assertIn("kraken.com", seen["url"])
        self.assertTrue(seen["url"].startswith(
            "https://api.ashbyhq.com/posting-api/job-board/kraken.com?"))


class TestWorkday(unittest.TestCase):
    BOARD = {"tenant": "nvidia", "shard": "wd5", "site": "NVIDIA", "company": "NVIDIA"}

    def test_parse_fuzzy_dates(self):
        payload = {"jobPostings": [
            {"title": "Engineer A", "locationsText": "Remote",
             "postedOn": "Posted Today", "externalPath": "/job/a"},
            {"title": "Engineer B", "locationsText": "Santa Clara",
             "postedOn": "Posted 3 days ago", "externalPath": "/job/b"},
            {"title": "Engineer C", "locationsText": "Remote",
             "postedOn": "Posted Yesterday", "externalPath": "/job/c"},
        ]}
        jobs = workday.parse(payload, self.BOARD, now=NOW)
        self.assertEqual(len(jobs), 3)
        self.assertEqual(jobs[0].posted_at.day, 7)
        self.assertEqual(jobs[1].posted_at.day, 4)
        self.assertEqual(jobs[2].posted_at.day, 6)
        self.assertTrue(all(j.date_only for j in jobs))
        self.assertTrue(jobs[0].url.startswith("https://nvidia.wd5.myworkdayjobs.com"))

    def test_parse_detail_exact_date(self):
        payload = {"jobPostingInfo": {
            "jobReqId": "JR123", "jobTitle": "Engineer A",
            "location": "Remote", "postedOn": "2026-12-05T00:00:00.000Z",
            "jobDescription": "Build GPUs.", "payRange": "$100k-$150k",
        }}
        job = workday.parse_detail(payload, self.BOARD, url="https://x/job/a")
        self.assertIsNotNone(job)
        self.assertEqual(job.posted_at.day, 5)
        self.assertEqual(job.description, "Build GPUs.")

    def test_fetch_pages_with_stub(self):
        payload = json.dumps({
            "total": 1,
            "jobPostings": [{"title": "Engineer A", "locationsText": "Remote",
                             "postedOn": "Posted Today", "externalPath": "/job/a"}],
        }).encode()
        jobs = workday.fetch(self.BOARD, http_get=stub_bytes(payload))
        self.assertEqual(len(jobs), 1)


class TestSmartRecruiters(unittest.TestCase):
    def test_parse_list_no_dates(self):
        payload = {"totalFound": 1, "content": [{
            "id": "1", "name": "Engineer",
            "company": {"name": "Bosch"},
            "location": {"city": "Stuttgart", "country": "Germany"},
            "ref": "https://jobs.smartrecruiters.com/BoschGroup/1",
        }]}
        jobs = smartrecruiters.parse(payload, {"slug": "BoschGroup"})
        self.assertEqual(jobs[0].company, "Bosch")
        self.assertEqual(jobs[0].location, "Stuttgart, Germany")
        self.assertIsNone(jobs[0].posted_at)  # undated: gate fails closed


class TestWorkable(unittest.TestCase):
    def test_parse_jobs_array(self):
        payload = {"name": "Hugging Face", "jobs": [{
            "shortcode": "ABC123", "title": "ML Engineer",
            "location": {"city": "Paris", "country": "France"},
            "url": "https://apply.workable.com/huggingface/j/ABC123/",
            "published": "2026-12-06T09:00:00Z",
            "description": "Build models.",
        }]}
        jobs = workable.parse(payload, {"slug": "huggingface"})
        self.assertEqual(jobs[0].id, "workable:ABC123")
        self.assertEqual(jobs[0].posted_at.day, 6)


class TestRecruitee(unittest.TestCase):
    def test_parse_offers(self):
        payload = {"offers": [{
            "id": 7, "title": "Backend Engineer", "location": "Amsterdam",
            "careers_url": "https://bunq.recruitee.com/o/backend-engineer",
            "created_at": "2026-12-07T07:00:00Z",
            "description": "Build banking.",
            "salary": {"min": 60000, "max": 80000, "currency": "EUR"},
        }]}
        jobs = recruitee.parse(payload, {"slug": "bunq", "company": "bunq"})
        self.assertEqual(jobs[0].salary_raw, "60000 - 80000 - EUR")
        self.assertEqual(jobs[0].posted_at.day, 7)

    def _offer(self, **overrides):
        offer = {
            "id": 1, "title": "Engineer", "location": "Berlin, Germany",
            "careers_url": "https://x.recruitee.com/o/engineer",
            "created_at": "2026-12-07T07:00:00Z",
            "description": "Build things.",
        }
        offer.update(overrides)
        return {"offers": [offer]}

    def test_parse_bool_remote(self):
        # Live feed: `remote` is a bool on every offer (219 True / 590
        # False on the tgs board, 7 Dec 2026). It must not reach
        # normalise_work_mode as text (bool has no .strip()).
        jobs = recruitee.parse(self._offer(remote=True),
                               {"slug": "tgs", "company": "TransPerfect"})
        self.assertEqual(jobs[0].work_mode, "remote")

    def test_parse_bool_remote_false_falls_back(self):
        jobs = recruitee.parse(self._offer(remote=False),
                               {"slug": "tgs", "company": "TransPerfect"})
        self.assertEqual(jobs[0].work_mode, "unknown")  # Berlin, no signal

    def test_parse_bool_hybrid_and_on_site(self):
        jobs = recruitee.parse(self._offer(remote=False, hybrid=True),
                               {"slug": "tgs", "company": "TransPerfect"})
        self.assertEqual(jobs[0].work_mode, "hybrid")
        jobs = recruitee.parse(
            self._offer(remote=False, hybrid=False, on_site=True),
            {"slug": "tgs", "company": "TransPerfect"})
        self.assertEqual(jobs[0].work_mode, "onsite")

    def test_parse_remote_beats_location_text(self):
        jobs = recruitee.parse(
            self._offer(remote=True, location="On-site in Berlin"),
            {"slug": "tgs", "company": "TransPerfect"})
        self.assertEqual(jobs[0].work_mode, "remote")


class TestNormaliseWorkMode(unittest.TestCase):
    def test_bool_input(self):
        from discovery.models import normalise_work_mode
        self.assertEqual(normalise_work_mode(True), "remote")
        self.assertEqual(normalise_work_mode(False), "unknown")

    def test_non_string_input_is_unknown(self):
        from discovery.models import normalise_work_mode
        self.assertEqual(normalise_work_mode({"city": "Berlin"}), "unknown")
        self.assertEqual(normalise_work_mode(None), "unknown")


class TestPersonio(unittest.TestCase):
    def test_parse_xml(self):
        payload = """<workzag-jobs>
          <position>
            <id>42</id><name>Product Designer</name>
            <office>Vienna</office>
            <jobUrl>https://deskbird.jobs.personio.de/job/42</jobUrl>
            <jobDescriptions><jobDescription>Design things.</jobDescription></jobDescriptions>
          </position>
        </workzag-jobs>"""
        jobs = personio.parse(payload, {"slug": "deskbird", "company": "deskbird"})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Product Designer")
        self.assertIsNone(jobs[0].posted_at)  # undated list XML


class TestBreezy(unittest.TestCase):
    def test_parse_array(self):
        payload = [{
            "id": 9, "position": "Support Engineer", "company": "Demo Co",
            "location": "Remote", "url": "https://demo.breezy.hr/p/9",
            "published_date": "2026-12-05T10:00:00Z",
            "description": "Help customers.",
        }]
        jobs = breezy.parse(payload, {"slug": "demo"})
        self.assertEqual(jobs[0].title, "Support Engineer")
        self.assertEqual(jobs[0].posted_at.day, 5)

    def test_parse_real_board_shape(self):
        # Live shape (busha board, 7 Dec 2026): title in `name`,
        # location/company are dicts, no description/compensation keys.
        payload = [{
            "id": "028b444045e201",
            "name": "Business Development Manager (Financial Services)",
            "url": "https://busha.breezy.hr/p/028b444045e201-business-development-manager-financial-services",
            "published_date": "2026-10-08T11:57:12.624Z",
            "type": {"id": "fullTime", "name": "Full-Time"},
            "location": {"country": {"name": "Kenya", "id": "KE"},
                         "city": "Nairobi", "primary": True,
                         "is_remote": False, "name": "Nairobi, KE"},
            "department": "Business Development",
            "salary": "",
            "company": {"name": "Busha", "logo_url": None,
                        "friendly_id": "busha"},
        }]
        jobs = breezy.parse(payload, {"slug": "busha", "company": "Busha"})
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job.title,
                         "Business Development Manager (Financial Services)")
        self.assertEqual(job.company, "Busha")
        self.assertIsInstance(job.company, str)
        self.assertEqual(job.location, "Nairobi, KE")
        self.assertIsInstance(job.location, str)
        self.assertEqual(job.work_mode, "unknown")
        self.assertEqual(job.posted_at.day, 8)
        self.assertEqual(job.description, "")

    def test_parse_dict_location_without_name(self):
        payload = [{
            "id": "1", "name": "Engineer",
            "location": {"country": {"name": "Germany", "id": "DE"},
                         "city": "Berlin", "is_remote": False},
            "company": {"name": "Acme"},
            "url": "https://acme.breezy.hr/p/1",
            "published_date": "2026-12-07T10:00:00Z",
        }]
        jobs = breezy.parse(payload, {"slug": "acme"})
        self.assertEqual(jobs[0].location, "Berlin, Germany")

    def test_parse_remote_location_flag(self):
        payload = [{
            "id": "1", "name": "Engineer",
            "location": {"city": "", "country": {"name": "", "id": ""},
                         "is_remote": True, "name": "Remote"},
            "company": {"name": "Acme"},
            "url": "https://acme.breezy.hr/p/1",
            "published_date": "2026-12-07T10:00:00Z",
        }]
        jobs = breezy.parse(payload, {"slug": "acme"})
        self.assertEqual(jobs[0].work_mode, "remote")
        self.assertEqual(jobs[0].location, "Remote")



class TestWrongShapePayloads(unittest.TestCase):
    """Review fix (7 Dec 2026): a wrong-shape payload (list, string,
    None, or a jobs key that is not a list) used to leak a raw
    AttributeError from several parsers. Every parser must raise
    FetchError — the type the registry and scheduler expect."""

    def test_all_dict_parsers_reject_wrong_shapes(self):
        from discovery import jsearch
        from discovery.http_client import FetchError

        # (parse, board, key) — each adapter's list lives under its own key.
        parsers = [
            (greenhouse.parse, {"slug": "acme"}, "jobs"),
            (ashby.parse, {"slug": "acme"}, "jobs"),
            (workable.parse, {"slug": "acme"}, "jobs"),
            (smartrecruiters.parse, {"slug": "acme"}, "content"),
            (recruitee.parse, {"slug": "acme"}, "offers"),
            (workday.parse, {"tenant": "acme", "shard": "wd5", "site": "x"},
             "jobPostings"),
        ]
        for parse, board, key in parsers:
            for bad in (["not", "a", "dict"], "string", None,
                        {key: "notalist"}):
                with self.assertRaises(FetchError, msg=f"{parse.__module__} {bad!r}"):
                    parse(bad, board)
        for bad in (["not", "a", "dict"], "string", None, {"data": "notalist"}):
            with self.assertRaises(FetchError, msg=f"jsearch {bad!r}"):
                jsearch.parse(bad)

    def test_non_dict_items_are_skipped_not_fatal(self):
        jobs = greenhouse.parse(
            {"jobs": ["junk", {"id": "1", "title": "Engineer",
                               "absolute_url": "https://x/j/1",
                               "first_published": "2026-12-01T00:00:00Z",
                               "content": "Build things.",
                               "location": {"name": "Remote"}}]},
            {"slug": "acme"},
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Engineer")


if __name__ == "__main__":
    unittest.main()
