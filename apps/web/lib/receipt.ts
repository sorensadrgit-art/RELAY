// Mirrors relay_worker.verification.verifier.Receipt (carried in the terminal event).
export type ReceiptStatus = "VERIFIED" | "PARTIAL" | "BLOCKED";

export interface ReceiptClaim {
  field: string;
  value: string;
  evidence_id: string;
  kind: "text" | "date" | "money";
  url: string | null;
  retrieved_at: string | null;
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
