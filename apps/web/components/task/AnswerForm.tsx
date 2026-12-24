"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { BUTTON, INPUT, PANEL } from "@/lib/ui";

interface Props {
  question: string;
  onSubmit: (answer: string) => Promise<void>;
}

export function AnswerForm({ question, onSubmit }: Props) {
  const [answer, setAnswer] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const canSubmit = answer.trim().length > 0 && !submitting && !sent;

  async function submit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit(answer.trim());
      setSent(true); // one answer per question; the task moves on and this form unmounts
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      className={`${PANEL} border border-warning/40`}
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <p className="font-medium">{question}</p>
      <label className="flex flex-col gap-2">
        <span className="font-medium">Your answer</span>
        <input
          className={INPUT}
          type="text"
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void submit();
            }
          }}
          maxLength={2000}
          required
        />
      </label>
      {error && <Alert>{error}</Alert>}
      <button
        type="submit"
        disabled={!canSubmit}
        className={`${BUTTON} self-start`}
      >
        {sent ? "Sent" : submitting ? "Sending…" : "Send answer"}
      </button>
    </form>
  );
}
