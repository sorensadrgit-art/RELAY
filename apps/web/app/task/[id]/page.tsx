"use client";

import { use, useEffect, useRef, useState } from "react";

import { Orb } from "@/components/orb/Orb";
import { Receipt } from "@/components/receipt/Receipt";
import { AnswerForm } from "@/components/task/AnswerForm";
import { EventList } from "@/components/task/EventList";
import { TaskActions } from "@/components/task/TaskActions";
import { Alert } from "@/components/ui/Alert";
import {
  answerTask,
  cancelTask,
  getTask,
  listEvents,
  type TaskEventRead,
  type TaskRead,
} from "@/lib/api";
import { STATE_LABELS, stateFromEvent, TERMINAL_TYPES, type ReceiptData, type TaskState } from "@/lib/receipt";
import { BUTTON_SECONDARY } from "@/lib/ui";

const POLL_MS = 1000; // progress must reach the screen within 2 s

export default function TaskPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [task, setTask] = useState<TaskRead | null>(null);
  const [events, setEvents] = useState<TaskEventRead[]>([]);
  const [error, setError] = useState<string | null>(null); // the initial load failed
  const [cancelError, setCancelError] = useState<string | null>(null); // Stop failed
  const [lost, setLost] = useState<string | null>(null); // the last poll failed; the next may not
  const [attempt, setAttempt] = useState(0); // bump to retry the initial load after an error
  const after = useRef(0);
  const terminal = events.find((e) => TERMINAL_TYPES.has(e.type));
  const receipt = (terminal?.payload as { receipt?: ReceiptData } | undefined)?.receipt ?? null;
  // The task waits for an answer while its newest event (heartbeats aside) is the question.
  const latest = events.filter((e) => e.type !== "task.heartbeat").at(-1);
  const question =
    !terminal && latest?.type === "task.needs_input"
      ? (latest.payload as { question?: unknown }).question
      : undefined;
  const taskState: TaskState =
    (latest?.type === "task.step"
      ? "RUNNING"
      : latest?.type === "task.input_received"
        ? "QUEUED"
        : latest && stateFromEvent(latest.type)) ||
    ((task?.state as TaskState | undefined) ?? "RECEIVED");

  const retry = () => {
    // Reset here, on the user action, not inside the effect: synchronous setState in
    // an effect body cascades renders (react-hooks/set-state-in-effect).
    after.current = 0;
    setEvents([]);
    setError(null);
    setLost(null);
    setAttempt((a) => a + 1);
  };

  useEffect(() => {
    let stop = false;
    getTask(id).then(
      (t) => {
        if (!stop) setTask(t);
      },
      (e: Error) => {
        if (!stop) setError(e.message);
      },
    );
    async function tick() {
      if (stop) return;
      try {
        const batch = await listEvents(id, after.current);
        setLost(null);
        if (batch.length) {
          after.current = batch[batch.length - 1]!.seq;
          // Dedupe by seq: strict-mode double effects and a poll in flight at unmount replay a batch.
          setEvents((prev) => {
            const seen = new Set(prev.map((e) => e.seq));
            return [...prev, ...batch.filter((e) => !seen.has(e.seq))];
          });
        }
        if (batch.some((e) => TERMINAL_TYPES.has(e.type))) return;
      } catch (e) {
        setLost(e instanceof Error ? e.message : "Lost connection");
      }
      setTimeout(tick, POLL_MS);
    }
    void tick();
    return () => {
      stop = true;
    };
  }, [id, attempt]);

  return (
    <div className="flex flex-col gap-6 py-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-4">
          <Orb state={taskState} />
          <div className="min-w-0">
            <h1 className="text-xl font-semibold">{task?.objective ?? "Your request"}</h1>
            {/* The receipt owns role=status once there is one; a cancel or failure has none. */}
            {!receipt && (
              <p role="status" className="text-muted">
                {STATE_LABELS[taskState]}
              </p>
            )}
          </div>
        </div>
        {/* No second Stop while a stop is being acknowledged (activity matches). */}
        {!terminal && taskState !== "CANCEL_REQUESTED" && (
          <button
            type="button"
            className={BUTTON_SECONDARY}
            onClick={() =>
              cancelTask(id)
                .then(() => setCancelError(null))
                .catch((e: Error) => setCancelError(e.message))
            }
          >
            Stop
          </button>
        )}
      </div>
      {cancelError && (
        <Alert>
          {cancelError}
          <button
            type="button"
            className={`${BUTTON_SECONDARY} self-start`}
            onClick={() =>
              cancelTask(id)
                .then(() => setCancelError(null))
                .catch((e: Error) => setCancelError(e.message))
            }
          >
            Try stopping again
          </button>
        </Alert>
      )}
      {(error ?? lost) && <Alert>{error ?? lost}</Alert>}
      {/* Poll failures recover on their own; a failed initial load needs a manual retry. */}
      {error && (
        <button type="button" className={`${BUTTON_SECONDARY} self-start`} onClick={retry}>
          Try again
        </button>
      )}
      {typeof question === "string" && (
        <AnswerForm question={question} onSubmit={(answer) => answerTask(id, answer)} />
      )}
      {receipt && <Receipt receipt={receipt} />}
      {terminal && task && <TaskActions taskId={id} saved={task.saved} canSave={receipt !== null} />}
      <EventList events={events} />
    </div>
  );
}
