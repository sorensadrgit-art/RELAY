"use client";

import { useId, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { deleteContext, uploadContext, type ContextArtifactRead } from "@/lib/api";
import { BUTTON_SECONDARY } from "@/lib/ui";

export type Artifact = ContextArtifactRead;

const MAX_FILES = 5;
const MAX_BYTES = 10 * 1024 * 1024;
const TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

const label = (a: Artifact) =>
  `${a.media_type.replace("image/", "").toUpperCase()} · ${a.width}×${a.height} · ${Math.round(a.byte_size / 1024)} KB`;

/** Spec M02 attachments: up to five screenshots, checked client-side before the raw upload. */
export function ContextUpload({
  artifacts,
  onChange,
  disabled,
  onBusy = () => {},
}: {
  artifacts: Artifact[];
  onChange: (update: (prev: Artifact[]) => Artifact[]) => void;
  onBusy?: (busy: boolean) => void;
  disabled: boolean;
}) {
  const id = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const full = artifacts.length >= MAX_FILES;

  async function add(file: File) {
    setError(null);
    if (!TYPES.has(file.type)) return setError("Send a PNG, JPEG or WebP image.");
    if (file.size > MAX_BYTES) return setError("Uploads are capped at 10 MB.");
    setBusy(true);
    onBusy(true);
    try {
      const added = await uploadContext(file);
      onChange((prev) => [...prev, added]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setBusy(false);
      onBusy(false);
    }
  }

  function remove(a: Artifact) {
    deleteContext(a.id)
      .then(() => onChange((prev) => prev.filter((x) => x.id !== a.id)))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Could not remove"));
  }

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="font-medium">
        Add a screenshot (optional)
      </label>
      <input
        id={id}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        disabled={disabled || busy || full}
        aria-describedby={`${id}-hint`}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) void add(file);
        }}
        className="min-h-11 text-sm text-muted file:mr-3 file:min-h-11 file:rounded-lg file:border-0 file:bg-elevated file:px-4 file:font-medium file:text-foreground disabled:cursor-not-allowed"
      />
      <p id={`${id}-hint`} className="text-sm text-muted">
        {busy ? "Uploading…" : full ? "Up to 5 screenshots." : "PNG, JPEG or WebP, up to 10 MB each. Uploaded as soon as you choose it, deleted when the task ends or after 24 hours. RELAY cannot read screenshots yet."}
      </p>
      {artifacts.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {artifacts.map((a) => (
            <li key={a.id} className="flex items-center gap-2 rounded-lg bg-elevated py-1 pl-3 pr-1 text-sm">
              <span>{label(a)}</span>
              <button
                type="button"
                aria-label={`Remove ${label(a)}`}
                className={`${BUTTON_SECONDARY} border-0 px-2`}
                onClick={() => remove(a)}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}
