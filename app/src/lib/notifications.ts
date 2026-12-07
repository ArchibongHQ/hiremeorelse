// Desktop notification delivery (Tauri notification plugin).
//
// The Python sidecar decides what is due; this module delivers it.
// It runs only inside the Tauri shell: outside it (plain browser,
// Space demo) every call fails closed and pending events simply
// stay pending for the next poll. Permission is requested on first
// use only — the first due event, or the "Send test notification"
// button — never silently, and a denial stays silent afterwards.
import {
  isPermissionGranted,
  requestPermission,
  sendNotification,
} from "@tauri-apps/plugin-notification";
import type { ApiClient } from "./api";
import type { NotificationEvent } from "./types";

export type NotificationPermission =
  | "granted"
  | "prompt"
  | "denied"
  | "unavailable";

let permissionAskedThisSession = false;

export async function notificationPermission(): Promise<NotificationPermission> {
  try {
    if (await isPermissionGranted()) return "granted";
    return permissionAskedThisSession ? "denied" : "prompt";
  } catch {
    // Not running inside the Tauri shell (browser / demo).
    return "unavailable";
  }
}

/** Deliver due events through the OS notification centre. Returns how many were sent. */
export async function deliverDueNotifications(api: ApiClient): Promise<number> {
  let events: NotificationEvent[];
  try {
    events = await api.getDueNotifications();
  } catch {
    return 0;
  }
  let delivered = 0;
  for (const event of events) {
    try {
      let granted = await isPermissionGranted();
      if (!granted) {
        // Ask once per session; a "no" is respected, not re-asked.
        if (permissionAskedThisSession) continue;
        permissionAskedThisSession = true;
        granted = (await requestPermission()) === "granted";
        if (!granted) continue;
      }
      await sendNotification({ title: event.title, body: event.body });
      await api.ackNotification(event.id);
      delivered += 1;
    } catch {
      // Not in the Tauri shell — leave the event pending for next poll.
      continue;
    }
  }
  return delivered;
}

/** Poll the sidecar for due notifications while the app is open. */
export function startNotificationPoller(
  api: ApiClient,
  intervalMs = 60000,
): () => void {
  const tick = () => {
    void deliverDueNotifications(api);
  };
  tick();
  const id = window.setInterval(tick, intervalMs);
  return () => window.clearInterval(id);
}
