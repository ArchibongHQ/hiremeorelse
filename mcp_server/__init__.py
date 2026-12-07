# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""HireMeOrElse MCP server package (PRD §11, D12).

Stdio + Streamable HTTP transports, protocol pinned to the 2026-07-28
semantics: no sessions, no ``Mcp-Session-Id``, no ``initialize``
handshake, no deprecated HTTP+SSE. Stdlib only.
"""

__version__ = "0.1.0"
__all__ = ["__version__"]
