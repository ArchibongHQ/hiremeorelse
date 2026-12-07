# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — opt-in localhost token tests. AGPL-3.0.
"""Tests for hiremeorelse.local_auth: the shared opt-in Bearer token
for the sidecar and MCP localhost transports. Stdlib only; no network,
no server, no secrets beyond the literal fake tokens below."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hiremeorelse.local_auth import (  # noqa: E402
    ENV_LOCAL_TOKEN,
    ENV_MCP_TOKEN,
    ENV_SIDECAR_TOKEN,
    is_authorized,
    parse_bearer,
    resolve_token,
    tokens_match,
)

FAKE = "fake-token-for-test-only"


class TestResolveToken(unittest.TestCase):
    def setUp(self):
        self._saved = {name: os.environ.get(name) for name in
                       (ENV_LOCAL_TOKEN, ENV_SIDECAR_TOKEN, ENV_MCP_TOKEN)}
        for name in self._saved:
            os.environ.pop(name, None)

    def tearDown(self):
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_no_token_anywhere_is_open(self):
        self.assertIsNone(resolve_token())

    def test_explicit_argument_wins_over_env(self):
        os.environ[ENV_LOCAL_TOKEN] = "from-env"
        self.assertEqual(resolve_token("from-arg"), "from-arg")

    def test_first_env_name_wins(self):
        os.environ[ENV_SIDECAR_TOKEN] = "sidecar-token"
        os.environ[ENV_LOCAL_TOKEN] = "shared-token"
        self.assertEqual(
            resolve_token(env_names=(ENV_SIDECAR_TOKEN, ENV_LOCAL_TOKEN)),
            "sidecar-token")
        self.assertEqual(
            resolve_token(env_names=(ENV_LOCAL_TOKEN, ENV_SIDECAR_TOKEN)),
            "shared-token")

    def test_blank_explicit_falls_through_to_env(self):
        os.environ[ENV_LOCAL_TOKEN] = "from-env"
        self.assertEqual(resolve_token("   "), "from-env")
        self.assertEqual(resolve_token(""), "from-env")

    def test_blank_env_counts_as_unset(self):
        os.environ[ENV_LOCAL_TOKEN] = "   "
        os.environ[ENV_SIDECAR_TOKEN] = ""
        self.assertIsNone(
            resolve_token(env_names=(ENV_SIDECAR_TOKEN, ENV_LOCAL_TOKEN)))

    def test_whitespace_padded_token_is_stripped(self):
        # Gstack informational (7 Dec 2026): resolve_token checked
        # value.strip() but returned the raw value, while parse_bearer
        # strips the presented side — a padded configured token could
        # never match. The configured side is stripped now, on both
        # the explicit and the env path.
        self.assertEqual(resolve_token("  from-arg  "), "from-arg")
        os.environ[ENV_LOCAL_TOKEN] = "\tfrom-env\n"
        self.assertEqual(resolve_token(), "from-env")


class TestParseBearer(unittest.TestCase):
    def test_valid_bearer(self):
        self.assertEqual(parse_bearer(f"Bearer {FAKE}"), FAKE)

    def test_scheme_case_insensitive(self):
        self.assertEqual(parse_bearer(f"bearer {FAKE}"), FAKE)
        self.assertEqual(parse_bearer(f"BEARER {FAKE}"), FAKE)

    def test_missing_or_wrong_scheme_is_none(self):
        self.assertIsNone(parse_bearer(None))
        self.assertIsNone(parse_bearer(""))
        self.assertIsNone(parse_bearer(f"Basic {FAKE}"))
        self.assertIsNone(parse_bearer(FAKE))

    def test_bare_bearer_with_no_token_is_none(self):
        self.assertIsNone(parse_bearer("Bearer"))
        self.assertIsNone(parse_bearer("Bearer   "))


class TestTokensMatch(unittest.TestCase):
    def test_equal_matches(self):
        self.assertTrue(tokens_match(FAKE, FAKE))

    def test_different_does_not_match(self):
        self.assertFalse(tokens_match("wrong-token", FAKE))
        self.assertFalse(tokens_match(FAKE, "wrong-token"))

    def test_missing_side_never_matches(self):
        self.assertFalse(tokens_match(None, FAKE))
        self.assertFalse(tokens_match(FAKE, None))
        self.assertFalse(tokens_match("", FAKE))
        self.assertFalse(tokens_match(FAKE, ""))


class TestIsAuthorized(unittest.TestCase):
    def test_open_when_no_token_configured(self):
        # No token anywhere: any request, header or not, is authorised.
        self.assertTrue(is_authorized(None, None))
        self.assertTrue(is_authorized("", None))
        self.assertTrue(is_authorized("Bearer anything", None))
        self.assertTrue(is_authorized(None, ""))
        self.assertTrue(is_authorized("Bearer anything", ""))

    def test_correct_bearer_authorised(self):
        self.assertTrue(is_authorized(f"Bearer {FAKE}", FAKE))

    def test_padded_configured_token_authorises(self):
        # The reported failure end to end: a token configured with
        # accidental surrounding whitespace must still authorise the
        # clean token presented in the header.
        expected = resolve_token("  " + FAKE + " ")
        self.assertTrue(is_authorized(f"Bearer {FAKE}", expected))

    def test_missing_wrong_or_other_scheme_refused(self):
        self.assertFalse(is_authorized(None, FAKE))
        self.assertFalse(is_authorized("", FAKE))
        self.assertFalse(is_authorized("Bearer wrong-token", FAKE))
        self.assertFalse(is_authorized(f"Basic {FAKE}", FAKE))
        self.assertFalse(is_authorized(FAKE, FAKE))


if __name__ == "__main__":
    unittest.main()
