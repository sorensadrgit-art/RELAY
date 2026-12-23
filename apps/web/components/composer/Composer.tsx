"use client";

import { useState } from "react";

interface Props {
  onSubmit: (objective: string, url?: string) => Promise<void>;
  disabled: boolean;
}

export function Composer({ onSubmit, disabled }: Props) {
  const [objective, setObjective] = useState("");
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canSubmit = objective.trim().length > 0 && !disabled && !submitting;

  async function submit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit(objective.trim(), url.trim() || undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      className="flex flex-col gap-4 rounded-xl bg-surface p-4 sm:p-5"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <label className="flex flex-col gap-2">
        <span className="font-medium">What do you need to find?</span>
        <textarea
          className="min-h-28 rounded-lg bg-elevated px-3 py-3 text-base placeholder:text-muted"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void submit();
            }
          }}
          placeholder="e.g. the summer soccer program for my 8 year old in Philadelphia"
          maxLength={2000}
          required
        />
      </label>
      <label className="flex flex-col gap-2">
        <span className="font-medium">Page address (optional)</span>
        <input
          className="min-h-11 rounded-lg bg-elevated px-3 text-base placeholder:text-muted"
          type="url"
          inputMode="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://"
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
        className="min-h-11 rounded-lg bg-accent px-5 font-semibold text-background disabled:cursor-not-allowed disabled:bg-elevated disabled:text-muted"
      >
        {submitting ? "Sending…" : "Find it"}
      </button>
    </form>
  );
}
