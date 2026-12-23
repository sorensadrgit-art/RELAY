// Mirrors relay_worker.verification.verifier.Receipt (carried in the terminal event).
export type ReceiptStatus = "VERIFIED" | "PARTIAL" | "BLOCKED";

export interface ReceiptClaim {
  field: string;
  value: string;
  evidence_id: string;
  kind: "text" | "date" | "money" | "url" | "phone";
  url: string | null;
  retrieved_at: string | null;
  reason?: string | null;
}

export interface ReceiptData {
  status: ReceiptStatus;
  confirmed: ReceiptClaim[];
  uncertain: ReceiptClaim[];
  missing: { field: string; value: string }[];
  next_action: { label: string; url: string } | null;
  blocked_code: string | null;
}

export const TERMINAL_TYPES = new Set([
  "task.verified",
  "task.partial",
  "task.blocked",
  "task.failed",
  "task.cancelled",
  "task.outcome_unknown",
]);

export function fieldLabel(field: string): string {
  const first = field.replace(/_/g, " ");
  return first.charAt(0).toUpperCase() + first.slice(1);
}

export type TaskState =
  | "RECEIVED"
  | "NEEDS_INPUT"
  | "QUEUED"
  | "RUNNING"
  | "VERIFYING"
  | "VERIFIED"
  | "PARTIAL"
  | "BLOCKED"
  | "FAILED"
  | "CANCEL_REQUESTED"
  | "CANCELLED"
  | "OUTCOME_UNKNOWN";

/** States the user can still stop (mirrors relay_api.domain.states.LIVE_STATES). */
export const LIVE = new Set<TaskState>([
  "RECEIVED",
  "NEEDS_INPUT",
  "QUEUED",
  "RUNNING",
  "VERIFYING",
  "CANCEL_REQUESTED",
]);

export const STATE_LABELS: Record<TaskState, string> = {
  RECEIVED: "Request received",
  NEEDS_INPUT: "Needs your input",
  QUEUED: "Queued",
  RUNNING: "Working",
  VERIFYING: "Checking sources",
  VERIFIED: "Verified",
  PARTIAL: "Partial result",
  BLOCKED: "Blocked",
  FAILED: "Failed",
  CANCEL_REQUESTED: "Stopping",
  CANCELLED: "Cancelled",
  OUTCOME_UNKNOWN: "Outcome unknown",
};

/** `task.<state>` → the state; null for events that are not state changes (step, heartbeat…). */
export function stateFromEvent(type: string): TaskState | null {
  const s = type.replace(/^task\./, "").toUpperCase();
  return s in STATE_LABELS ? (s as TaskState) : null;
}
