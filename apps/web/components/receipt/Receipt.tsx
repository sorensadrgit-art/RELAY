import { fieldLabel, type ReceiptClaim, type ReceiptData } from "@/lib/receipt";
import { BUTTON, PANEL } from "@/lib/ui";

const STATUS = {
  VERIFIED: { label: "Verified", meaning: "Every fact below was found on its source page.", tone: "text-success", icon: "✓" },
  PARTIAL: { label: "Partial", meaning: "Some facts were found; the rest are not published on the pages read.", tone: "text-warning", icon: "◐" },
  BLOCKED: { label: "Blocked", meaning: "RELAY could not read any page for this request.", tone: "text-danger", icon: "⊘" },
} as const;

function host(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

function Source({ claim }: { claim: ReceiptClaim }) {
  if (!claim.url) return <span className="text-muted">No source</span>;
  return (
    <span className="flex flex-col">
      {/* Visible text stays the short host; the full address is the accessible
          name so same-host citations stay distinguishable to screen readers. */}
      <a href={claim.url} target="_blank" rel="noopener noreferrer" className="text-info underline" aria-label={claim.url}>
        {host(claim.url)}
      </a>
      {claim.retrieved_at && (
        <time dateTime={claim.retrieved_at} className="text-sm text-muted">
          read {new Date(claim.retrieved_at).toLocaleString()}
        </time>
      )}
    </span>
  );
}

export function Receipt({ receipt }: { receipt: ReceiptData }) {
  const s = STATUS[receipt.status];
  const rows = [
    ...receipt.confirmed.map((c) => ({ key: `c-${c.field}-${c.evidence_id}`, field: c.field, value: c.value, note: null, claim: c })),
    // A refused destination is never printed: the address itself is the problem.
    ...receipt.uncertain.map((c) => ({
      key: `u-${c.field}-${c.evidence_id}`,
      field: c.field,
      value: c.kind === "url" && c.reason === "destination not public" ? c.reason : c.value,
      note: "Unconfirmed",
      claim: c,
    })),
    ...receipt.missing.map((m) => ({ key: `m-${m.field}`, field: m.field, value: m.value, note: null, claim: null })),
  ];
  return (
    <section aria-labelledby="receipt-heading" className={PANEL}>
      <div>
        <p role="status" className={`flex items-center gap-2 text-2xl font-semibold ${s.tone}`}>
          <span aria-hidden="true">{s.icon}</span>
          <span id="receipt-heading">{s.label}</span>
        </p>
        <p className="text-muted">{s.meaning}</p>
      </div>
      {rows.length > 0 && (
        <table className="w-full table-fixed border-separate border-spacing-y-1 break-words text-left">
          <caption className="sr-only">Facts and their sources</caption>
          <thead>
            <tr className="text-sm text-muted">
              <th scope="col" className="px-2 font-medium">Fact</th>
              <th scope="col" className="px-2 font-medium">Found</th>
              <th scope="col" className="px-2 font-medium">Source</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="rounded-lg bg-elevated align-top">
                <th scope="row" className="rounded-l-lg px-2 py-2 font-medium">{fieldLabel(r.field)}</th>
                <td className="px-2 py-2">
                  {r.value}
                  {r.note && <span className="ml-2 text-sm text-warning">{r.note}</span>}
                </td>
                <td className="rounded-r-lg px-2 py-2">{r.claim ? <Source claim={r.claim} /> : <span className="text-muted">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {receipt.next_action && (
        <a
          href={receipt.next_action.url}
          target="_blank"
          rel="noopener noreferrer"
          className={`${BUTTON} self-start`}
        >
          {receipt.next_action.label}
        </a>
      )}
    </section>
  );
}
