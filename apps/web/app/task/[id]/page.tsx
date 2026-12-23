"use client";

import { use, useEffect, useRef, useState } from "react";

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
import { TERMINAL_TYPES, type ReceiptData } from "@/lib/receipt";
import { BUTTON_SECONDARY } from "@/lib/ui";

const POLL_MS = 1000; // progress must reach the screen within 2 s

export default function TaskPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [task, setTask] = useState<TaskRead | null>(null);
  const [events, setEvents] = useState<TaskEventRead[]>([]);
  const [error, setError] = useState<string | null>(null);
  const after = useRef(0);
  const terminal = events.find((e) => TERMINAL_TYPES.has(e.type));
  const receipt = (terminal?.payload as { receipt?: ReceiptData } | undefined)?.receipt ?? null;
  // The task waits for an answer while its newest event (heartbeats aside) is the question.
  const latest = events.filter((e) => e.type !== "task.heartbeat").at(-1);
  const question =
    !terminal && latest?.type === "task.needs_input"
      ? (latest.payload as { question?: unknown }).question
      : undefined;

  useEffect(() => {
    let stop = false;
    getTask(id).then(setTask, (e: Error) => setError(e.message));
    async function tick() {
      if (stop) return;
      try {
        const batch = await listEvents(id, after.current);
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
        setError(e instanceof Error ? e.message : "Lost connection");
      }
      setTimeout(tick, POLL_MS);
    }
    void tick();
    return () => {
      stop = true;
    };
  }, [id]);

  return (
    <div className="flex flex-col gap-6 py-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h1 className="text-xl font-semibold">{task?.objective ?? "Your request"}</h1>
        {!terminal && (
          <button
            type="button"
            className={BUTTON_SECONDARY}
            onClick={() => cancelTask(id).catch((e: Error) => setError(e.message))}
          >
            Stop
          </button>
        )}
      </div>
      {error && <Alert>{error}</Alert>}
      {typeof question === "string" && (
        <AnswerForm question={question} onSubmit={(answer) => answerTask(id, answer)} />
      )}
      {receipt && <Receipt receipt={receipt} />}
      {receipt && task && <TaskActions taskId={id} saved={task.saved} />}
      <EventList events={events} />
    </div>
  );
}
