import type { TaskEventRead } from "@/lib/api";

const LABELS: Record<string, string> = {
  "task.received": "Request received",
  "task.queued": "Queued",
  "task.needs_input": "Needs your input",
  "task.running": "Working",
  "task.verifying": "Checking sources",
  "task.verified": "Verified",
  "task.partial": "Partial result",
  "task.blocked": "Blocked",
  "task.failed": "Failed",
  "task.cancel_requested": "Stopping",
  "task.cancelled": "Cancelled",
  "task.outcome_unknown": "Outcome unknown",
};

export function eventText(e: TaskEventRead): string {
  const { text, question } = e.payload as { text?: unknown; question?: unknown };
  if (typeof text === "string") return text;
  if (e.type === "task.needs_input" && typeof question === "string") return question;
  return LABELS[e.type] ?? e.type;
}

export function EventList({ events }: { events: TaskEventRead[] }) {
  const shown = [...events]
    .filter((e) => e.type !== "task.heartbeat")
    .sort((a, b) => a.seq - b.seq);
  return (
    // The live region wraps the list: axe forbids role=log on <ol> itself.
    <section role="log" aria-live="polite" aria-label="Progress">
      <ol className="flex flex-col gap-2">
        {shown.map((e) => (
        <li key={e.seq} className="flex gap-3 rounded-lg bg-surface px-3 py-2">
          <time dateTime={e.at} className="shrink-0 tabular-nums text-muted">
            {new Date(e.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
          </time>
          <span>{eventText(e)}</span>
        </li>
        ))}
      </ol>
    </section>
  );
}
