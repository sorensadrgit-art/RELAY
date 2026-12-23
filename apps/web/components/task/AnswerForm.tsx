"use client";

import { useState } from "react";

interface Props {
  question: string;
  onSubmit: (answer: string) => Promise<void>;
}

export function AnswerForm({ question, onSubmit }: Props) {
  const [answer, setAnswer] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canSubmit = answer.trim().length > 0 && !submitting;

  async function submit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit(answer.trim());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      className="flex flex-col gap-4 rounded-xl border border-warning/40 bg-surface p-4 sm:p-5"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <p className="font-medium">{question}</p>
      <label className="flex flex-col gap-2">
        <span className="font-medium">Your answer</span>
        <input
          className="min-h-11 rounded-lg bg-elevated px-3 text-base placeholder:text-muted"
          type="text"
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void submit();
            }
          }}
          maxLength={2000}
          required
        />
      </label>
      {error && (
        <p role="alert" className="rounded-lg border border-danger/40 px-3 py-2 text-danger">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={!canSubmit}
        className="min-h-11 self-start rounded-lg bg-accent px-5 font-semibold text-background disabled:cursor-not-allowed disabled:bg-elevated disabled:text-muted"
      >
        {submitting ? "Sending…" : "Send answer"}
      </button>
    </form>
  );
}
