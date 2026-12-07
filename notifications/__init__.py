# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — native desktop notifications. AGPL-3.0.
"""Native desktop notifications with reminders.

Local-first reminders, delivered by the Tauri notification plugin on
the desktop (no server, no push service, no FCM/APNs). The Python
sidecar owns the *decision* — what is due, when, and whether the
user asked for it — and the React frontend delivers each due event
through the OS notification centre. The app never sends a
notification the user did not opt into: every type defaults OFF.

Content rule: a notification carries counts and role titles only.
Never a secret, a key, CV text, or a cover letter.

How it works
-------------
- :class:`NotificationSettings` mirrors the Preferences fields
  (``hiremeorelse.config.Preferences``) — master switch, one toggle
  per reminder type, and a quiet-hours window.
- :class:`ReminderScheduler` is pure decision logic with an injected
  clock, so tests drive it with a fake clock and never wait for a
  real schedule. The sidecar calls :meth:`ReminderScheduler.check`
  with a snapshot of live state (pending approvals, today's
  submissions, today's new roles) each time the frontend polls
  ``GET /api/v1/notifications/due``.
- Scheduled kinds (approvals, digest) fire at the heartbeat times
  (the same 1–5×/day rhythm as the email heartbeat, D11); event
  kinds (submitted, new roles) fire when the snapshot changes.
  Nothing fires during quiet hours, and nothing fires when there
  is nothing to report — an empty queue never produces a
  notification.
- State lives in ``notifications.json`` under the user's data
  directory, written atomically (``hiremeorelse.atomic``), so a
  restart never re-fires or loses a pending event.
"""
