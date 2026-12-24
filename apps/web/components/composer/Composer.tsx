"use client";

import { useState } from "react";

import { ContextUpload, type Artifact } from "@/components/composer/ContextUpload";
import { PushToTalk } from "@/components/composer/PushToTalk";
import { Alert } from "@/components/ui/Alert";
import { BUTTON, INPUT, PANEL } from "@/lib/ui";

interface Props {
  onSubmit: (objective: string, url: string | undefined, artifactIds: string[]) => Promise<void>;
  disabled: boolean;
  voice?: boolean;
  onListening?: (listening: boolean) => void;
}

export function Composer({
  onSubmit,
  disabled,
  voice = process.env.NEXT_PUBLIC_RELAY_VOICE === "1",
  onListening = () => {},
}: Props) {
  const [objective, setObjective] = useState("");
  const [url, setUrl] = useState("");
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canSubmit = objective.trim().length > 0 && !disabled && !submitting && !uploading;

  async function submit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit(
        objective.trim(),
        url.trim() || undefined,
        artifacts.map((a) => a.id),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      className={PANEL}
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <label className="flex flex-col gap-2">
        <span className="font-medium">What do you need to find?</span>
        <textarea
          className={`${INPUT} min-h-28 py-3`}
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
      <PushToTalk
        enabled={voice}
        onListening={onListening}
        onTranscript={(text) => setObjective((o) => (o ? `${o} ${text}` : text))}
      />
      <label className="flex flex-col gap-2">
        <span className="font-medium">Page address (optional)</span>
        <input
          className={INPUT}
          type="url"
          inputMode="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://"
        />
      </label>
      <ContextUpload artifacts={artifacts} onChange={setArtifacts} onBusy={setUploading} disabled={disabled || submitting} />
      {error && <Alert>{error}</Alert>}
      <button
        type="submit"
        disabled={!canSubmit}
        className={BUTTON}
      >
        {submitting ? "Sending…" : "Find it"}
      </button>
    </form>
  );
}
