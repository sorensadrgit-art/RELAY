"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { listSaved, unsaveTask, type SavedList } from "@/lib/api";
import { STATE_LABELS, type TaskState } from "@/lib/receipt";
import { BUTTON_SECONDARY } from "@/lib/ui";

export default function SavedPage() {
  const [items, setItems] = useState<SavedList["items"] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function applyPage(page: SavedList) {
    setItems((prev) => {
      const seen = new Set((prev ?? []).map((i) => i.task_id));
      return [...(prev ?? []), ...page.items.filter((i) => !seen.has(i.task_id))];
    });
    setItems((prev) => [...(prev ?? []), ...page.items]);
    setCursor(page.next_cursor ?? null);
  }
  function fail(e: unknown) {
    setError(e instanceof Error ? e.message : "Could not load your saved results.");
  }

  useEffect(() => {
    listSaved().then(applyPage, fail);
  }, []);

  return (
    <div className="flex flex-col gap-6 py-6">
      <h1 className="text-xl font-semibold">Saved</h1>
      {error && <Alert>{error}</Alert>}
      {items && items.length === 0 && !error && (
        <p className="text-muted">Nothing saved yet. Save a result from its receipt.</p>
      )}
      <ul className="flex flex-col gap-2">
        {(items ?? []).map((s) => (
          <li
            key={s.task_id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-surface px-3 py-2"
          >
            <div className="min-w-0 flex-1">
              <Link href={`/task/${s.task_id}`} className="block truncate font-medium underline-offset-2 hover:underline">
                {s.objective}
              </Link>
              <p className="text-sm text-muted">
                <span>{STATE_LABELS[s.status as TaskState]}</span> · saved{" "}
                <time dateTime={s.saved_at}>{new Date(s.saved_at).toLocaleString()}</time>
              </p>
            </div>
            <button
              type="button"
              aria-label={`Remove: ${s.objective}`}
              className={BUTTON_SECONDARY}
              onClick={() =>
                unsaveTask(s.task_id)
                  .then(() => setItems((prev) => prev?.filter((x) => x.task_id !== s.task_id) ?? prev))
                  .catch(fail)
              }
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      {cursor && (
        <button
          type="button"
          onClick={() => listSaved(cursor).then(applyPage, fail)}
          className={`${BUTTON_SECONDARY} self-start`}
        >
          Load more
        </button>
      )}
    </div>
  );
}
