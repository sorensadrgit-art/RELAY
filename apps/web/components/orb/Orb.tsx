import { STATE_LABELS, type TaskState } from "@/lib/receipt";

export type OrbState = TaskState | "IDLE" | "LISTENING";

export const ORB_LABELS: Record<OrbState, string> = {
  ...STATE_LABELS,
  IDLE: "Ready",
  LISTENING: "Listening",
};

/** Spec §6: a CSS-only orb keyed by data-state. It mirrors status; it is never the only status. */
export function Orb({ state, size = "sm" }: { state: OrbState; size?: "sm" | "lg" }) {
  return (
    <div
      role="img"
      aria-label={ORB_LABELS[state]}
      data-state={state}
      className={`orb ${size === "lg" ? "orb-lg" : ""}`}
    >
      <span aria-hidden="true" className="orb-halo" />
      <span aria-hidden="true" className="orb-ring" />
      <span aria-hidden="true" className="orb-core" />
    </div>
  );
}
