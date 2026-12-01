"use client";
import { ExternalLink } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { usePigeon } from "@/lib/store";
import type { Review, ReviewDraft } from "@/lib/types";
import { Callout, Card, EmptyState, PageHead, Pill, SkeletonRows } from "../ui/bits";
import { Button } from "../ui/button";
import { useConfirm } from "../ui/confirm";
import { Select, Textarea } from "../ui/field";

const key = (d: ReviewDraft) => `${d.profile_id}:${d.username}`;
const msgs = (n: number) => `${n} message${n === 1 ? "" : "s"}`;

/** How many drafts are waiting, for the sidebar. Re-checked about every 15 s, and when `bump` changes. */
export function useReviewCount(enabled = true): number | null {
  const { onPoll } = usePigeon();
  const [n, setN] = React.useState<number | null>(null);
  React.useEffect(() => {
    if (!enabled) return;
    let live = true, ticks = 0;
    const load = () => api<Review>("GET", "/review").then((r) => live && setN(r.drafts.length)).catch(() => {});
    load();
    const off = onPoll(() => { if (++ticks % 5 === 0) load(); });
    return () => { live = false; off(); };
  }, [enabled, onPoll]);
  return n;
}

/** Every draft message waiting for approval, across all accounts: edit it, approve it, or skip it. */
export function ReviewPage() {
  const { onPoll } = usePigeon();
  const confirm = useConfirm();
  const [data, setData] = React.useState<Review | null>(null);
  const [err, setErr] = React.useState("");
  const [edits, setEdits] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState<Record<string, string>>({});
  const [account, setAccount] = React.useState("all");

  const load = React.useCallback(() => {
    api<Review>("GET", "/review").then((r) => { setData(r); setErr(""); }).catch((e) => setErr((e as Error).message));
  }, []);
  React.useEffect(() => {
    load();
    let ticks = 0;
    return onPoll(() => { if (++ticks % 5 === 0) load(); });
  }, [load, onPoll]);

  const take = (d: ReviewDraft) => setData((r) => r && { ...r, drafts: r.drafts.filter((x) => key(x) !== key(d)) });
  const drop = (k: string) => setEdits(({ [k]: _, ...r }) => r);
  // Approve always uses what is on screen: an unsaved edit is approved (and so saved) with it.
  const act = async (d: ReviewDraft, label: string, op: string, args: Record<string, unknown>, ok: string) => {
    const k = key(d);
    setBusy((b) => ({ ...b, [k]: label }));
    try {
      await api("POST", `/review/${d.profile_id}/op`, { op, args });
      take(d); drop(k); toast.success(ok);
      return true;
    } catch (e) {
      toast.error(`Couldn't do that for u/${d.username}: ${(e as Error).message}`);
      return false;
    } finally { setBusy(({ [k]: _, ...r }) => r); }
  };
  const approve = (d: ReviewDraft) => {
    const m = edits[key(d)];
    return act(d, "Approving…", "lead_approve", m != null ? { username: d.username, message: m } : { username: d.username }, `Approved the message to u/${d.username}`);
  };
  const skip = (d: ReviewDraft) => act(d, "Skipping…", "lead_skip", { username: d.username }, `Skipped u/${d.username}`);

  if (err && !data) return <><PageHead title="Review" /><Callout tone="bad" action={<Button size="sm" onClick={load}>Try again</Button>}>Couldn&apos;t load the messages. {err}</Callout></>;
  if (!data) return <><PageHead title="Review" /><SkeletonRows n={4} /></>;

  const accounts = [...new Set(data.drafts.map((d) => d.account))];
  const shown = data.drafts.filter((d) => account === "all" || d.account === account);
  const approveAll = async () => {
    if (!(await confirm({ title: `Approve ${msgs(shown.length)}?`, body: "Approved messages go out when the account's agent runs in a sending mode, up to its daily limit.", action: `Approve ${shown.length}` }))) return;
    for (const d of shown) if (!(await approve(d))) break;
  };

  return (
    <>
      <PageHead title="Review" sub="Messages the agent wrote, waiting for your OK. Approving doesn't send: it goes out when that account's agent runs."
        actions={shown.length > 1 ? <Button variant="primary" onClick={approveAll}>Approve all ({shown.length})</Button> : undefined} />
      {accounts.length > 1 && (
        <div className="mb-4"><Select aria-label="Account" value={account} onChange={(e) => setAccount(e.target.value)} className="w-full sm:w-60">
          <option value="all">All accounts ({data.drafts.length})</option>
          {accounts.map((a) => <option key={a} value={a}>{a} ({data.drafts.filter((d) => d.account === a).length})</option>)}
        </Select></div>
      )}
      {shown.length === 0 ? (
        <Card><EmptyState title="Nothing is waiting for you" body="When an account's agent writes messages, they show up here for your approval." /></Card>
      ) : shown.map((d) => {
        const k = key(d), text = edits[k] ?? d.message, working = busy[k];
        return (
          <Card key={k} data-draft={d.username} aria-busy={!!working || undefined} className="mb-2.5 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <a href={`https://www.reddit.com/user/${d.username}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold">u/{d.username}<ExternalLink className="size-3 text-mute" aria-hidden /></a>
              <Pill>Match {d.fit}</Pill>
              {d.subreddit && <span className="text-xs text-mute">r/{d.subreddit}</span>}
              <span className="ml-auto text-xs text-mute">from {d.account}</span>
            </div>
            {d.reason && <p className="mt-1 text-sm text-mute">{d.reason}</p>}
            <Textarea aria-label={`Message to u/${d.username}`} className="mt-2 min-h-[84px]" disabled={!!working} value={text} onChange={(e) => setEdits({ ...edits, [k]: e.target.value })} />
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              {working ? <Button size="sm" loading>{working}</Button> : <>
                <Button size="sm" variant="primary" disabled={!text.trim()} onClick={() => approve(d)}>Approve</Button>
                <Button size="sm" onClick={() => skip(d)}>Skip</Button>
              </>}
            </div>
          </Card>
        );
      })}
      {data.not_here.length > 0 && (
        <p className="mt-4 text-sm text-mute">Not on this computer yet: {data.not_here.join(", ")}. Open an account here once and its messages show up.</p>
      )}
    </>
  );
}
