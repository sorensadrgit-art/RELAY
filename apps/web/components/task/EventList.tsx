import type { TaskEventRead } from "@/lib/api";
import { STATE_LABELS, stateFromEvent } from "@/lib/receipt";

export function eventText(e: TaskEventRead): string {
  const { text, question } = e.payload as { text?: unknown; question?: unknown };
  if (typeof text === "string") return text;
  if (e.type === "task.needs_input" && typeof question === "string") return question;
  const state = stateFromEvent(e.type);
  return state ? STATE_LABELS[state] : e.type;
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
