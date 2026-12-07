# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Heartbeat package (PRD §11, D11; Plan §9).

Digest builder + sender, per-host scheduler definitions, follow-up
draft logic, and the ``heartbeat_cli`` entry point. Stdlib only.
Templated text email, ~zero token cost — no LLM call anywhere in the
digest path.
"""

__version__ = "0.1.0"
__all__ = ["__version__"]
