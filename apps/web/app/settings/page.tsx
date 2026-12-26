"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Toggle } from "@/components/settings/Toggle";
import { Alert } from "@/components/ui/Alert";
import { exportData, getPreferences, getUsage, patchPreferences, requestDeletion, type UsageRead } from "@/lib/api";
import { clearToken, getToken, ownerIdFromToken } from "@/lib/auth";
import { applyPreferences, cachePreferences, type Preferences } from "@/lib/prefs";
import { BUTTON, BUTTON_SECONDARY, PANEL, PRIVACY_URL } from "@/lib/ui";

const REPO = "https://github.com/sorensadrgit-art/RELAY/issues";
const PREF_ROWS: { key: keyof Preferences; label: string; description: string }[] = [
  { key: "reduced_motion", label: "Reduced motion", description: "Still shapes instead of animation." },
  { key: "high_contrast", label: "High contrast", description: "Black background, brighter text." },
  { key: "large_text", label: "Large text", description: "Base text size 20 px instead of 16 px." },
];

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const id = `section-${title.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <section aria-labelledby={id} className={PANEL}>
      <h2 id={id} className="text-lg font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

export default function SettingsPage() {
  const router = useRouter();
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [usage, setUsage] = useState<UsageRead | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const token = getToken();
  const owner = token ? ownerIdFromToken(token) : null;

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : "Request failed");

  useEffect(() => {
    getPreferences().then((p) => {
      setPrefs(p);
      applyPreferences(p);
      cachePreferences(p);
    }, fail);
    getUsage().then(setUsage, fail);
  }, []);

  function setPref(key: keyof Preferences, value: boolean) {
    if (!prefs) return;
    const next = { ...prefs, [key]: value };
    setPrefs(next);
    applyPreferences(next);
    // Each response settles only its own key: an older response must not undo a newer toggle.
    const settle = (saved: boolean) =>
      setPrefs((prev) => {
        const merged = { ...(prev ?? next), [key]: saved };
        applyPreferences(merged);
        cachePreferences(merged);
        return merged;
      });
    patchPreferences({ [key]: value })
      .then((saved) => settle(saved[key]))
      .catch((e: unknown) => {
        settle(!value);
        fail(e);
      });
  }

  function signOut() {
    clearToken();
    router.replace("/signin");
  }

  async function download() {
    const data = await exportData();
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `relay-export-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.append(a); // Firefox ignores a click on a detached anchor
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0); // after the click has been handled
  }

  return (
    <div className="flex flex-col gap-6 py-6">
      <h1 className="text-xl font-semibold">Settings</h1>
      {error && <Alert>{error}</Alert>}

      <Section title="Profile">
        <p className="text-muted">Account id</p>
        <p className="break-all font-mono text-sm">{owner ?? "Not signed in"}</p>
        <button type="button" className={`${BUTTON_SECONDARY} self-start`} onClick={signOut}>
          Sign out
        </button>
      </Section>

      <Section title="Accessibility">
        {PREF_ROWS.map((row) => (
          <Toggle
            key={row.key}
            label={row.label}
            description={row.description}
            checked={prefs?.[row.key] ?? false}
            onChange={(v) => setPref(row.key, v)}
          />
        ))}
      </Section>

      <Section title="Usage">
        {usage ? (
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2">
            <dt className="text-muted">Since</dt>
            <dd>
              <time dateTime={usage.period_start}>
                {new Date(usage.period_start).toLocaleDateString(undefined, { timeZone: "UTC" })}
              </time>
            </dd>
            <dt className="text-muted">Tasks created</dt>
            <dd>{usage.tasks_created}</dd>
            {usage.limits.daily_tasks !== null && (
              <>
                <dt className="text-muted">Tasks today</dt>
                <dd>{`${usage.tasks_today} of ${usage.limits.daily_tasks}`}</dd>
              </>
            )}
            <dt className="text-muted">Tasks verified</dt>
            <dd>{usage.tasks_verified}</dd>
            <dt className="text-muted">Tool actions</dt>
            <dd>
              {usage.tool_actions}
            </dd>
            <dt className="text-muted">Estimated cost</dt>
            <dd>${(usage.est_cost_cents / 100).toFixed(2)}</dd>
            <dt className="text-muted">Limit per task</dt>
            <dd>
              {`${usage.limits.tool_actions} actions, $${(usage.limits.cost_cap_cents / 100).toFixed(2)}`}
            </dd>
          </dl>
        ) : (
          <p className="text-muted">Loading usage…</p>
        )}
      </Section>

      <Section title="Privacy">
        <p className="text-muted">
          Export everything RELAY holds for you as JSON, or delete it all. Screenshot bytes are
          never included in an export.
        </p>
        <div className="flex flex-wrap gap-3">
          <button type="button" className={BUTTON_SECONDARY} onClick={() => download().catch(fail)}>
            Export my data
          </button>
          {!confirming && (
            <button type="button" className={BUTTON_SECONDARY} onClick={() => setConfirming(true)}>
              Delete everything
            </button>
          )}
        </div>
        {confirming && (
          <div role="group" aria-label="Confirm deletion" className="flex flex-wrap items-center gap-3">
            <p>
              Delete every task, receipt and upload? This cannot be undone. A record that this
              account asked for the deletion is kept
              {usage?.limits.daily_tasks ? ", and today's task count until the day ends (UTC)" : ""}.
            </p>
            <button
              type="button"
              className={`${BUTTON} bg-danger`}
              onClick={() =>
                requestDeletion()
                  .then(() => signOut())
                  .catch((e: unknown) => {
                    setConfirming(false);
                    fail(e);
                  })
              }
            >
              Delete
            </button>
            <button type="button" className={BUTTON_SECONDARY} onClick={() => setConfirming(false)}>
              Keep
            </button>
          </div>
        )}
      </Section>

      <Section title="Support">
        <p className="text-muted">
          Questions or problems: open an issue on the{" "}
          <a href={REPO} className="text-info underline" rel="noreferrer">
            RELAY repository
          </a>
          . What happens to your data:{" "}
          <a href={PRIVACY_URL} className="text-info underline" rel="noreferrer">
            Privacy notice
          </a>
          .
        </p>
      </Section>
    </div>
  );
}
