"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { cancelTask, listTasks, type TaskList, type TaskRead } from "@/lib/api";
import { LIVE, STATE_LABELS, type TaskState } from "@/lib/receipt";
import { BUTTON_SECONDARY } from "@/lib/ui";

type Filter = "all" | "running" | "finished";
const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "running", label: "Running" },
  { key: "finished", label: "Finished" },
];

export default function ActivityPage() {
  const [tasks, setTasks] = useState<TaskRead[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [error, setError] = useState<string | null>(null);

  function applyPage(page: TaskList) {
    // Dedupe by id: the dev double-effect and a "Load more" race can both replay a page.
    setTasks((prev) => {
      const seen = new Set((prev ?? []).map((t) => t.id));
      return [...(prev ?? []), ...page.items.filter((t) => !seen.has(t.id))];
    });
    setTasks((prev) => [...(prev ?? []), ...page.items]);
    setCursor(page.next_cursor ?? null);
  }
  function fail(e: unknown) {
    setError(e instanceof Error ? e.message : "Could not load your activity.");
  }

  useEffect(() => {
    listTasks().then(applyPage, fail);
  }, []);

  async function stop(id: string) {
    try {
      await cancelTask(id);
      setTasks((prev) =>
        prev?.map((t) => (t.id === id ? { ...t, state: "CANCEL_REQUESTED" } : t)) ?? prev,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not stop the task.");
    }
  }

  const shown = (tasks ?? []).filter((t) => {
    const live = LIVE.has(t.state as TaskState);
    return filter === "all" || (filter === "running") === live;
  });

  return (
    <div className="flex flex-col gap-6 py-6">
      <h1 className="text-xl font-semibold">Activity</h1>
      <div role="group" aria-label="Filter by status" className="flex gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            aria-pressed={filter === f.key}
            onClick={() => setFilter(f.key)}
            className={`${BUTTON_SECONDARY} ${filter === f.key ? "border-accent text-accent" : ""}`}
          >
            {f.label}
          </button>
        ))}
      </div>
      {error && <Alert>{error}</Alert>}
      {tasks && shown.length === 0 && !error && (
        <p className="text-muted">
          {tasks.length === 0 ? "No tasks yet. Start one from Home." : "Nothing matches this filter."}
        </p>
      )}
      <ul className="flex flex-col gap-2">
        {shown.map((t) => (
          <li
            key={t.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-surface px-3 py-2"
          >
            <div className="min-w-0 flex-1">
              <Link href={`/task/${t.id}`} className="block truncate font-medium underline-offset-2 hover:underline">
                {t.objective}
              </Link>
              <p className="text-sm text-muted">
                <span>{STATE_LABELS[t.state as TaskState] ?? t.state}</span> ·{" "}
                <time dateTime={t.created_at}>{new Date(t.created_at).toLocaleString()}</time>
              </p>
            </div>
            {LIVE.has(t.state as TaskState) && t.state !== "CANCEL_REQUESTED" && (
              <button
                type="button"
                aria-label={`Stop: ${t.objective}`}
                onClick={() => stop(t.id)}
                className={BUTTON_SECONDARY}
              >
                Stop
              </button>
            )}
          </li>
        ))}
      </ul>
      {cursor && (
        <button
          type="button"
          onClick={() => listTasks({ cursor }).then(applyPage, fail)}
          className={`${BUTTON_SECONDARY} self-start`}
        >
          Load more
        </button>
      )}
    </div>
  );
}
