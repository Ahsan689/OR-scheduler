"use client";

import { useCallback, useEffect, useState } from "react";

import { Panel } from "@/components/Panel";
import { type AuditEvent, type AuditListResponse, fetchAudit } from "@/lib/api";

const PAGE_SIZE = 25;

const ENTITY_FILTERS = [
  { label: "All entities", value: "" },
  { label: "Cases", value: "case" },
  { label: "Proposals", value: "proposal" },
];

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; data: AuditListResponse };

function formatWhen(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function sourceTone(source: string): string {
  switch (source) {
    case "optimizer":
      return "bg-blue-500/10 text-blue-700 dark:text-blue-300";
    case "import":
      return "bg-amber-500/10 text-amber-700 dark:text-amber-300";
    case "system":
      return "bg-violet-500/10 text-violet-700 dark:text-violet-300";
    default:
      return "bg-black/5 text-black/70 dark:bg-white/10 dark:text-white/70";
  }
}

// Summarise before -> after as the keys whose value changed, newest fields win.
function summariseChange(event: AuditEvent): string {
  const before = event.before ?? {};
  const after = event.after ?? {};
  const keys = Array.from(
    new Set([...Object.keys(before), ...Object.keys(after)]),
  );
  if (keys.length === 0) return "—";
  const parts = keys.slice(0, 4).map((key) => {
    const b = before[key as keyof typeof before];
    const a = after[key as keyof typeof after];
    if (key in before && key in after && b !== a) {
      return `${key}: ${fmt(b)} → ${fmt(a)}`;
    }
    if (!(key in before) && key in after) return `${key}: ${fmt(a)}`;
    return `${key}: ${fmt(a ?? b)}`;
  });
  const more = keys.length > 4 ? ` +${keys.length - 4} more` : "";
  return parts.join(" · ") + more;
}

function fmt(value: unknown): string {
  if (value === null || value === undefined) return "∅";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export default function AuditPage() {
  const [entity, setEntity] = useState("");
  const [offset, setOffset] = useState(0);
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(
    (signal: AbortSignal) => {
      setState({ kind: "loading" });
      fetchAudit(
        { entity_type: entity || undefined, limit: PAGE_SIZE, offset },
        signal,
      )
        .then((data) => setState({ kind: "ready", data }))
        .catch((err: unknown) => {
          if (signal.aborted) return;
          setState({
            kind: "error",
            message: err instanceof Error ? err.message : "Unknown error",
          });
        });
    },
    [entity, offset],
  );

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const total = state.kind === "ready" ? state.data.total : 0;
  const shownTo = state.kind === "ready" ? offset + state.data.events.length : 0;

  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">Audit trail</h1>
        <p className="text-sm opacity-60">
          Every change is recorded — who, what, before/after, when.{" "}
          <a href="/dashboard" className="underline">
            ← Dashboard
          </a>
        </p>
      </header>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label className="text-sm">
          <span className="mr-2 opacity-60">Entity</span>
          <select
            value={entity}
            onChange={(e) => {
              setEntity(e.target.value);
              setOffset(0);
            }}
            className="rounded-md border border-black/15 bg-transparent px-2 py-1 text-sm dark:border-white/20"
          >
            {ENTITY_FILTERS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        {state.kind === "ready" && (
          <span className="text-xs opacity-60">
            {total === 0 ? "No events" : `Showing ${offset + 1}–${shownTo} of ${total}`}
          </span>
        )}
      </div>

      <Panel title="Events" subtitle="Newest first">
        {state.kind === "loading" && (
          <p className="text-sm opacity-70">Loading audit log…</p>
        )}

        {state.kind === "error" && (
          <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-4 text-sm text-red-600 dark:text-red-400">
            Could not load the audit log: {state.message}
            <div className="mt-1 opacity-70">
              The audit view is limited to the coordinator and admin roles.
            </div>
          </div>
        )}

        {state.kind === "ready" && state.data.events.length === 0 && (
          <p className="text-sm opacity-70">No audit events match this filter.</p>
        )}

        {state.kind === "ready" && state.data.events.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide opacity-60">
                <tr>
                  <th className="py-2 pr-4">When</th>
                  <th className="py-2 pr-4">Actor</th>
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Entity</th>
                  <th className="py-2 pr-4">Change</th>
                  <th className="py-2 pr-4">Source</th>
                </tr>
              </thead>
              <tbody>
                {state.data.events.map((event) => (
                  <tr
                    key={event.id}
                    className="border-t border-black/5 align-top dark:border-white/5"
                  >
                    <td className="whitespace-nowrap py-2 pr-4 tabular-nums opacity-80">
                      {formatWhen(event.created_at)}
                    </td>
                    <td className="py-2 pr-4 font-medium">{event.actor}</td>
                    <td className="whitespace-nowrap py-2 pr-4 font-mono text-xs">
                      {event.action}
                    </td>
                    <td className="whitespace-nowrap py-2 pr-4 opacity-80">
                      {event.entity_type}
                      {event.entity_id != null ? ` #${event.entity_id}` : ""}
                    </td>
                    <td className="py-2 pr-4 text-xs opacity-80">
                      {summariseChange(event)}
                    </td>
                    <td className="py-2 pr-4">
                      <span
                        className={`rounded px-1.5 py-0.5 text-xs font-medium ${sourceTone(
                          event.source,
                        )}`}
                      >
                        {event.source}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {state.kind === "ready" && total > PAGE_SIZE && (
          <div className="mt-4 flex items-center justify-between text-sm">
            <button
              type="button"
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}
              disabled={offset === 0}
              className="rounded-md border border-black/15 px-3 py-1 disabled:opacity-40 dark:border-white/20"
            >
              ← Newer
            </button>
            <button
              type="button"
              onClick={() => setOffset((o) => o + PAGE_SIZE)}
              disabled={shownTo >= total}
              className="rounded-md border border-black/15 px-3 py-1 disabled:opacity-40 dark:border-white/20"
            >
              Older →
            </button>
          </div>
        )}
      </Panel>
    </main>
  );
}
