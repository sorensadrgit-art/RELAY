"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { deleteTask, saveTask, unsaveTask } from "@/lib/api";
import { BUTTON, BUTTON_SECONDARY } from "@/lib/ui";

/** Secondary result actions (spec §5 Result): keep the receipt, or delete the task (M14). */
export function TaskActions({
  taskId,
  saved: initial,
  canSave = true,
}: {
  taskId: string;
  saved: boolean;
  canSave?: boolean;
}) {
  const router = useRouter();
  const [saved, setSaved] = useState(initial);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = (action: () => Promise<void>) =>
    action().catch((e: unknown) => setError(e instanceof Error ? e.message : "Request failed"));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-3">
        {canSave && (
        <button
          type="button"
          aria-pressed={saved}
          className={BUTTON_SECONDARY}
          onClick={() =>
            run(async () => {
              await (saved ? unsaveTask(taskId) : saveTask(taskId));
              setSaved(!saved);
            })
          }
        >
          {saved ? "Saved" : "Save"}
        </button>
        )}
        {!confirming && (
          <button type="button" className={BUTTON_SECONDARY} onClick={() => setConfirming(true)}>
            Delete task
          </button>
        )}
      </div>
      {confirming && (
        <div role="group" aria-label="Confirm deletion" className="flex flex-wrap items-center gap-3">
          <p>Delete this task and its receipt?</p>
          <button
            type="button"
            className={`${BUTTON} bg-danger`}
            onClick={() =>
              run(async () => {
                await deleteTask(taskId);
                router.replace("/activity");
              })
            }
          >
            Delete
          </button>
          <button type="button" className={BUTTON_SECONDARY} onClick={() => setConfirming(false)}>
            Keep
          </button>
        </div>
      )}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}
