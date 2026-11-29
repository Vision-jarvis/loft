"use client";
import * as M from "@radix-ui/react-dropdown-menu";
import { Check, ChevronsUpDown, LogIn, Plus } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { usePigeon } from "@/lib/store";
import { Button, buttonStyles } from "./ui/button";
import { cn } from "@/lib/utils";
import { Modal } from "./ui/dialog";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "./ui/dropdown";
import { Field, Input } from "./ui/field";

const ROLE: Record<string, string> = { owner: "Owner", admin: "Admin", member: "Member" };

/** The sidebar's team switcher: your teams, then join another team with an invite code, or create one. */
export function TeamSwitcher() {
  const { s, act, refresh } = usePigeon();
  const [dialog, setDialog] = React.useState<"join" | "create" | null>(null);
  const teams = s.me?.teams ?? [];
  const cur = teams.find((t) => t.id === s.team) ?? teams[0];
  if (!cur) return null;
  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <button type="button" aria-label="Switch team"
            className={cn(buttonStyles({ variant: "secondary" }), "w-full justify-start px-3 text-left font-normal data-[state=open]:bg-hover")}>
            <span className="min-w-0 flex-1 truncate"><span className="font-medium">{cur.name}</span> <span className="text-mute">· {ROLE[cur.role] ?? cur.role}</span></span>
            <ChevronsUpDown className="size-4 shrink-0 text-mute" aria-hidden />
          </button>
        </MenuTrigger>
        <MenuContent align="start" className="w-[var(--radix-dropdown-menu-trigger-width)] min-w-60">
          <div className="px-2.5 pb-1 pt-1.5 text-xs font-medium text-mute">Teams</div>
          <M.RadioGroup value={String(cur.id)} onValueChange={(v) => act(() => api("POST", "/team/" + v))}>
            {teams.map((t) => (
              <M.RadioItem key={t.id} value={String(t.id)}
                className="flex cursor-pointer select-none items-center gap-2 rounded-md px-2.5 py-2 text-sm outline-none data-[highlighted]:bg-hover">
                <span className="min-w-0 flex-1 truncate">{t.name} <span className="text-mute">· {ROLE[t.role] ?? t.role}</span></span>
                <M.ItemIndicator><Check className="size-4" aria-hidden /></M.ItemIndicator>
              </M.RadioItem>
            ))}
          </M.RadioGroup>
          <MenuSeparator />
          <MenuItem onSelect={() => setDialog("join")}><LogIn className="size-4 text-mute" aria-hidden /> Join a team with an invite code</MenuItem>
          <MenuItem onSelect={() => setDialog("create")}><Plus className="size-4 text-mute" aria-hidden /> Create a team</MenuItem>
        </MenuContent>
      </Menu>
      <JoinTeam open={dialog === "join"} onClose={() => setDialog(null)} onDone={refresh} />
      <CreateTeam open={dialog === "create"} onClose={() => setDialog(null)} onDone={refresh} />
    </>
  );
}

function useSubmit(onClose: () => void, onDone: () => void) {
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState("");
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true); setErr("");
    try { await fn(); toast.success(ok); onClose(); onDone(); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return { busy, err, setErr, run };
}

function JoinTeam({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [code, setCode] = React.useState("");
  const { busy, err, setErr, run } = useSubmit(onClose, onDone);
  React.useEffect(() => { if (open) { setCode(""); setErr(""); } }, [open, setErr]);
  return (
    <Modal open={open} onOpenChange={(o) => !o && onClose()} title="Join a team" description="Paste the invite code someone on that team sent you. You'll switch to that team once you've joined.">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(() => api("POST", "/join", { code: code.trim() }), "Joined the team"); }}>
        <Field label="Invite code" hint="The whole code, including the part after the last dot.">
          <Input id="join_code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Paste the invite code" autoComplete="off" spellCheck={false} autoFocus />
        </Field>
        {err && <p className="text-sm text-bad" role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={!code.trim()}>Join team</Button>
        </div>
      </form>
    </Modal>
  );
}

function CreateTeam({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [name, setName] = React.useState("");
  const { busy, err, setErr, run } = useSubmit(onClose, onDone);
  React.useEffect(() => { if (open) { setName(""); setErr(""); } }, [open, setErr]);
  return (
    <Modal open={open} onOpenChange={(o) => !o && onClose()} title="Create a team" description="A separate workspace with its own accounts and members. You'll be its owner.">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(() => api("POST", "/teams", { name: name.trim() }), "Team created"); }}>
        <Field label="Team name">
          <Input id="new_team" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} placeholder="Acme agency" autoFocus />
        </Field>
        {err && <p className="text-sm text-bad" role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={!name.trim()}>Create team</Button>
        </div>
      </form>
    </Modal>
  );
}

