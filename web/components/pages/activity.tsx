"use client";
import * as React from "react";
import {
  Compass,
  Eye,
  Fingerprint,
  Globe,
  Heart,
  Search,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  UserPlus,
  Users,
} from "lucide-react";
import { api } from "@/lib/api";
import { usePigeon } from "@/lib/store";
import type { PigeonState } from "@/lib/types";
import { Callout, EmptyState, SkeletonRows } from "../ui/bits";
import { When } from "../ui/when";

export type AuditRow = {
  id?: number;
  at: number;
  email: string | null;
  action: string;
  detail: string;
  profile_id?: number | null;
};

const ROLE: Record<string, string> = { owner: "owner", admin: "admin", member: "member" };
const LEVEL: Record<string, string> = { run: "can open", edit: "can edit" };

export type ActivityCategory = "all" | "actions" | "infra" | "safety" | "team";

export function getCategory(action: string): ActivityCategory {
  if (action.startsWith("action.")) return "actions";
  if (action.startsWith("infra.")) return "infra";
  if (action.startsWith("safety.")) return "safety";
  return "team";
}

export function getActionIcon(action: string) {
  if (action.startsWith("action.browse")) return Compass;
  if (action.startsWith("action.read")) return Eye;
  if (action.startsWith("action.upvote")) return Heart;
  if (action.startsWith("action.join")) return UserPlus;
  if (action.startsWith("infra.proxy")) return Globe;
  if (action.startsWith("infra.fingerprint")) return Fingerprint;
  if (action.startsWith("infra.session")) return Terminal;
  if (action.startsWith("infra.error")) return ShieldAlert;
  if (action.startsWith("safety.")) return ShieldCheck;
  return Users;
}

const CATEGORY_TAGS: Record<ActivityCategory, { label: string; badge: string; dot: string }> = {
  all: { label: "All", badge: "bg-surface text-ink", dot: "bg-line2" },
  actions: { label: "Actions", badge: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20", dot: "bg-emerald-500" },
  infra: { label: "Infrastructure", badge: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20", dot: "bg-blue-500" },
  safety: { label: "Safety", badge: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20", dot: "bg-amber-500" },
  team: { label: "Team Admin", badge: "bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/20", dot: "bg-purple-500" },
};

/** One audit entry as a sentence ("owner@x.io changed bea@x.io's role to admin"), with names instead of ids. */
export function describe(a: AuditRow, s: PigeonState): { who: string; what: string; category: ActivityCategory } {
  const who = a.email || "Someone";
  const user = (id: string) => s.members?.find((m) => String(m.id) === id)?.email ?? "a former member";
  const acct = a.profile_id ? s.profiles?.find((p) => p.id === a.profile_id)?.name ?? "a deleted account" : "an account";
  const d = a.detail || "";
  let m: RegExpMatchArray | null;
  const category = getCategory(a.action);
  const what = ((): string => {
    switch (a.action) {
      // Actions
      case "action.browse": return `browsed ${d ? (d.startsWith("r/") ? d : `r/${d}`) : "feed"}`;
      case "action.read": return `read ${d}`;
      case "action.upvote": return `upvoted ${d}`;
      case "action.join": return `joined ${d ? (d.startsWith("r/") ? d : `r/${d}`) : "community"}`;
      // Infrastructure & Session
      case "infra.proxy": return `verified proxy exit IP (${d})`;
      case "infra.fingerprint": return `audited browser fingerprint: ${d}`;
      case "infra.session": return `browser session ${d}`;
      case "infra.error": return `device error: ${d}`;
      // Safety & Compliance
      case "safety.governor": return `governor quota notice: ${d}`;
      case "safety.pause": return `safety pacing cooldown: ${d}`;
      case "safety.ratelimit": return `Reddit rate-limit warning: ${d}`;
      case "safety.warmup": return `warm-up progression: ${d}`;
      // Team & Pigeon Config
      case "pigeon.logging_config": return `updated agency logging SOP (${d})`;
      case "member.role": return (m = d.match(/user (\d+) -> (\w+)/)) ? `changed ${user(m[1])}'s role to ${ROLE[m[2]] ?? m[2]}` : "changed someone's role";
      case "member.removed": return (m = d.match(/user (\d+)/)) ? `removed ${user(m[1])} from the team` : "removed someone from the team";
      case "member.joined": return `joined the team as ${d ? `${/^[aeiou]/.test(d) ? "an" : "a"} ${ROLE[d] ?? d}` : "a member"}`;
      case "invite.created": return `created an invite for a new ${ROLE[d] ?? "member"}`;
      case "profile.created": return `created the account ${d || acct}`;
      case "profile.deleted": return `deleted the account ${d || acct}`;
      case "profile.started": return `opened ${acct}${d ? ` on ${d}` : ""}`;
      case "profile.stopped": return `closed ${acct}`;
      case "profile.force_unlocked": return `force-unlocked ${acct}`;
      case "profile.synced": return `saved ${acct}`;
      case "profile.shared": return (m = d.match(/user (\d+):(\w+)/)) ? `shared ${acct} with ${user(m[1])} (${LEVEL[m[2]] ?? m[2]})` : `shared ${acct}`;
      case "profile.unshared": return (m = d.match(/user (\d+)/)) ? `stopped sharing ${acct} with ${user(m[1])}` : `stopped sharing ${acct}`;
      case "runner.added": return `added the cloud runner ${d.split(" ")[0] || ""}`.trim();
      case "runner.removed": return `removed the cloud runner ${d}`.trim();
      case "template.created": return `created the template ${d}`.trim();
      case "template.deleted": return `deleted the template ${d}`.trim();
      case "team.created": return `created the team ${d}`.trim();
      case "team.key_rotation_started": return "started rotating the team key";
      case "team.key_rotation_aborted": return "stopped a team key rotation";
      case "team.key_rotated": return "rotated the team key";
      case "pigeon.config": return `published the team's agent setup${(m = d.match(/version (\d+)/)) ? ` (version ${m[1]})` : ""}`;
      default: return `${a.action.replace(/[._]/g, " ")}${d ? `: ${d}` : ""}`;
    }
  })();
  return { who, what, category };
}

/** The team's history, newest first, with agency category filters and sentence descriptions. */
export function ActivityList() {
  const { s } = usePigeon();
  const [rows, setRows] = React.useState<AuditRow[] | null>(null);
  const [err, setErr] = React.useState("");
  const [category, setCategory] = React.useState<ActivityCategory>("all");
  const [search, setSearch] = React.useState("");

  React.useEffect(() => {
    api<AuditRow[]>("GET", "/audit")
      .then(setRows)
      .catch((e) => setErr(e.message));
  }, []);

  if (err) return <Callout tone="bad">Couldn&apos;t load the activity: {err}</Callout>;
  if (!rows) return <SkeletonRows n={6} />;
  if (!rows.length) return <EmptyState compact title="Nothing has happened yet" />;

  const counts: Record<ActivityCategory, number> = {
    all: rows.length,
    actions: rows.filter((r) => r.action.startsWith("action.")).length,
    infra: rows.filter((r) => r.action.startsWith("infra.")).length,
    safety: rows.filter((r) => r.action.startsWith("safety.")).length,
    team: rows.filter(
      (r) => !r.action.startsWith("action.") && !r.action.startsWith("infra.") && !r.action.startsWith("safety.")
    ).length,
  };

  const filtered = rows.filter((a) => {
    const cat = getCategory(a.action);
    if (category !== "all" && cat !== category) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const matchAction = a.action.toLowerCase().includes(q);
      const matchDetail = (a.detail || "").toLowerCase().includes(q);
      const matchEmail = (a.email || "").toLowerCase().includes(q);
      if (!matchAction && !matchDetail && !matchEmail) return false;
    }
    return true;
  });

  const categories: { id: ActivityCategory; label: string }[] = [
    { id: "all", label: "All Events" },
    { id: "actions", label: "Actions" },
    { id: "infra", label: "Infrastructure" },
    { id: "safety", label: "Safety & Compliance" },
    { id: "team", label: "Team Admin" },
  ];

  return (
    <div className="space-y-4">
      {/* Category Filter Bar */}
      <div className="flex flex-col gap-2 pt-1 pb-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Activity Categories">
          {categories.map((c) => {
            const active = category === c.id;
            return (
              <button
                key={c.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setCategory(c.id)}
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition-colors ${
                  active
                    ? "bg-ink text-on-ink shadow-sm"
                    : "bg-surface hover:bg-hover text-mute hover:text-ink border border-line"
                }`}
              >
                <span>{c.label}</span>
                <span
                  className={`rounded-full px-1.5 py-0.2 text-[10px] tabular-nums ${
                    active ? "bg-white/20 text-white" : "bg-hover text-mute"
                  }`}
                >
                  {counts[c.id]}
                </span>
              </button>
            );
          })}
        </div>
        <div className="relative min-w-44 max-w-xs">
          <Search className="absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-mute" aria-hidden />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search activity..."
            className="w-full rounded-md border border-line bg-card py-1 pl-8 pr-2.5 text-xs placeholder:text-mute focus:border-ink focus:outline-none"
          />
        </div>
      </div>

      {/* Rows */}
      {filtered.length === 0 ? (
        <EmptyState compact title="No activities match the current filter" />
      ) : (
        <ol className="divide-y divide-line">
          {filtered.map((a, i) => {
            const x = describe(a, s);
            const Icon = getActionIcon(a.action);
            const meta = CATEGORY_TAGS[x.category];
            return (
              <li key={a.id || i} className="flex items-start gap-3 py-3 text-sm">
                <div
                  className={`mt-0.5 grid size-6 shrink-0 place-items-center rounded-md border border-line ${meta.badge}`}
                  title={meta.label}
                >
                  <Icon className="size-3.5" aria-hidden />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline gap-1.5">
                    <b className="font-medium">{x.who}</b>
                    <span className="text-ink">{x.what}</span>
                  </div>
                  <div className="mt-0.5 flex items-center gap-2 text-xs text-mute">
                    <span className={`inline-block size-1.5 rounded-full ${meta.dot}`} aria-hidden />
                    <span className="capitalize">{meta.label}</span>
                    <span>&middot;</span>
                    <When t={a.at} />
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
