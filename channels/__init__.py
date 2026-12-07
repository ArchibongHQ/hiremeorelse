# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — delivery channels. AGPL-3.0.
"""Outbound delivery channels (email heartbeat, native notifications,
Telegram, WhatsApp).

Each channel is an independent opt-in: turning one on never turns on
another. Every channel carries the same content — the digest's counts
+ top 3 actions + role titles — never a full report, never CV text,
never a secret. Every channel is fail-closed: a failed send never
blocks the queue and never retries in a tight loop.
"""

from channels.whatsapp import WhatsAppConfig, WhatsAppError

__all__ = ["WhatsAppConfig", "WhatsAppError"]
