"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Composer } from "@/components/composer/Composer";
import { Orb } from "@/components/orb/Orb";
import { createTask } from "@/lib/api";

export default function Home() {
  const router = useRouter();
  const [listening, setListening] = useState(false);
  return (
    <div className="flex flex-col gap-6 py-6">
      <Orb state={listening ? "LISTENING" : "IDLE"} size="lg" />
      <h1 className="text-3xl font-semibold tracking-tight">Find it, with proof.</h1>
      <p className="max-w-prose text-muted">
        Describe what you need. RELAY reads public pages, checks each fact against its source and
        hands you a receipt with links. It never signs you up for anything.
      </p>
      <Composer
        disabled={false}
        onListening={setListening}
        onSubmit={async (objective, url, artifactIds) => {
          const task = await createTask(objective, url, artifactIds);
          router.push(`/task/${task.id}`);
        }}
      />
    </div>
  );
}
