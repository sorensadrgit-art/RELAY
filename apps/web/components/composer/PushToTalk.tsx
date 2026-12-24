"use client";

import { useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { BUTTON_SECONDARY } from "@/lib/ui";

// Minimal typing for the Web Speech API: TypeScript's DOM lib does not ship it.
interface RecognitionResultEvent {
  resultIndex: number;
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
}
interface Recognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((e: RecognitionResultEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: ((e: unknown) => void) | null;
  start(): void;
  stop(): void;
}
declare global {
  interface Window {
    SpeechRecognition?: new () => Recognition;
    webkitSpeechRecognition?: new () => Recognition;
  }
}

const MIC_UNAVAILABLE = "Microphone unavailable; type your request instead.";

/** Spec §3 voice: explicit start/stop, browser does the transcription (D-4), never auto-submits. */
export function PushToTalk({
  enabled,
  onTranscript,
  onListening,
}: {
  enabled: boolean;
  onTranscript: (text: string) => void;
  onListening: (listening: boolean) => void;
}) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recognition = useRef<Recognition | null>(null);
  const Ctor = typeof window === "undefined" ? undefined : (window.SpeechRecognition ?? window.webkitSpeechRecognition);

  useEffect(() => () => recognition.current?.stop(), []);

  if (!enabled || !Ctor) return null;

  function start() {
    setError(null);
    const r = new Ctor!();
    r.continuous = false;
    r.interimResults = false;
    r.lang = navigator.language;
    r.onresult = (e) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]!;
        if (res.isFinal) onTranscript(res[0].transcript.trim());
      }
    };
    r.onerror = () => setError(MIC_UNAVAILABLE);
    r.onend = () => {
      recognition.current = null;
      setListening(false);
      onListening(false);
    };
    recognition.current = r;
    r.start();
    setListening(true);
    onListening(true);
  }

  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted">
        Voice is transcribed by your browser&apos;s speech service, not by RELAY. Review the text before
        sending.
      </p>
      <div className="flex items-center gap-3">
        <button
          type="button"
          aria-pressed={listening}
          className={BUTTON_SECONDARY}
          onClick={() => (listening ? recognition.current?.stop() : start())}
        >
          {listening ? "Stop" : "Start talking"}
        </button>
        {listening && <p role="status">Listening…</p>}
      </div>
      {error && <Alert>{error}</Alert>}
    </div>
  );
}
