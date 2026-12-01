// The scout backend: finds people who have the ICP's problems, with NO Reddit login. It reads public Reddit pages anonymously
// (lib/scout/anon.ts), reads each post with DeepSeek, and returns graded leads with their comment + DM drafts. It never posts,
// sends or signs in anywhere. The extension (or anything else holding the token) submits a job and polls it.
//
//   SCOUT_TOKEN=... DEEPSEEK_API_KEY=... npx tsx backend/server.ts
//
// API (all but /healthz need  Authorization: Bearer <SCOUT_TOKEN>):
//   GET  /healthz                 -> { ok, llm }        (llm = a model key is configured on the server)
//   POST /v1/scout                -> 202 { id }         body { cfg, product, map, known[], seen[] }; header X-Llm-Key overrides the server key
//   GET  /v1/scout/:id            -> { id, state, map, leads[], seen[], error? }
//   POST /v1/scout/:id/stop       -> { ok }
// One job at a time (409 otherwise): signed-out reads are limited per IP, so jobs share the budget.
import { createServer as httpServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import { randomBytes, timingSafeEqual } from 'node:crypto';
import { chatJsonWith } from '../lib/llm-core';
import { anonymousReddit } from '../lib/scout/anon';
import { sleepMs, type Deps } from '../lib/scout/deps';
import { EMPTY_STATE, runScout, Stop, type ScoutIO } from '../lib/scout/pipeline';
import type { Lead, ProblemMap, Product, ScoutConfig, ScoutState } from '../lib/types';

export interface ServerOpts {
  token: string;
  llmKey?: string; // server-side DeepSeek key (optional if clients send X-Llm-Key)
  model?: string;
  userAgent?: string;
  gapMs?: number; // between Reddit requests (signed-out reads are limited hard, default 6s)
  /** Tests inject a fake model and a fake Reddit. */
  makeDeps?: (llmKey: string) => Deps;
  log?: (line: string) => void;
}

interface Job {
  id: string;
  state: ScoutState;
  map: ProblemMap | null;
  leads: Map<string, Lead>;
  seen: Set<string>;
  error?: string;
  stop: boolean;
  finishedAt: number;
}

const MAX_BODY = 2_000_000;
const DEFAULT_CFG: ScoutConfig = { icp: '', days: 30, maxSearches: 40, maxProspects: 60, mineComments: true, expand: true, writeMessages: true };

const num = (v: unknown, d: number, min: number, max: number) => (typeof v === 'number' && Number.isFinite(v) ? Math.min(max, Math.max(min, Math.round(v))) : d);
const strs = (v: unknown, n: number) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string').slice(0, n) : []);

/** Clamp whatever a client sent into a valid config, so a bad body can never ask for 10,000 searches. */
export function cleanCfg(raw: unknown): ScoutConfig {
  const c = (raw ?? {}) as Partial<ScoutConfig>;
  return {
    icp: typeof c.icp === 'string' ? c.icp.slice(0, 4000) : '',
    days: num(c.days, DEFAULT_CFG.days, 1, 365),
    maxSearches: num(c.maxSearches, DEFAULT_CFG.maxSearches, 5, 120),
    maxProspects: num(c.maxProspects, DEFAULT_CFG.maxProspects, 5, 300),
    mineComments: c.mineComments !== false,
    expand: c.expand !== false,
    writeMessages: c.writeMessages !== false,
  };
}

const same = (a: string, b: string) => {
  const x = Buffer.from(a);
  const y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
};

export function createScoutServer(o: ServerOpts): Server {
  if (!o.token || o.token.length < 16) throw new Error('SCOUT_TOKEN must be set to at least 16 characters.');
  const log = o.log ?? ((l: string) => console.log(l));
  const jobs = new Map<string, Job>();
  let active: Job | null = null;

  const depsFor = (key: string): Deps =>
    o.makeDeps?.(key) ?? {
      llm: (c) => chatJsonWith({ deepseekKey: key, model: o.model ?? 'deepseek-flash' }, c),
      rj: anonymousReddit({ userAgent: o.userAgent ?? 'pigeon-scout/1.0 (+https://trypigeon.in)' }),
      sleep: sleepMs,
      now: () => Date.now(),
    };

  const send = (res: ServerResponse, code: number, body: unknown) => {
    res.writeHead(code, {
      'Content-Type': 'application/json',
      'Access-Control-Allow-Origin': '*', // the token is the protection; the extension calls from its own origin
      'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Llm-Key',
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
      'Cache-Control': 'no-store',
    });
    res.end(JSON.stringify(body));
  };

  const readBody = (req: IncomingMessage) =>
    new Promise<unknown>((resolve, reject) => {
      let n = 0;
      const chunks: Buffer[] = [];
      req.on('data', (c: Buffer) => {
        n += c.length;
        if (n > MAX_BODY) { reject(Object.assign(new Error('Request too large'), { code: 413 })); req.destroy(); }
        else chunks.push(c);
      });
      req.on('end', () => {
        try { resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {}); }
        catch { reject(Object.assign(new Error('Body is not valid JSON'), { code: 400 })); }
      });
      req.on('error', reject);
    });

  const view = (j: Job) => ({ id: j.id, state: j.state, map: j.map, leads: [...j.leads.values()], seen: j.state.running ? [] : [...j.seen], error: j.error });

  async function run(j: Job, body: Record<string, unknown>, key: string) {
    const cfg = cleanCfg(body.cfg);
    const io: ScoutIO = {
      me: '',
      seen: new Set(strs(body.seen, 5000)),
      known: new Set(strs(body.known, 20000).map((u) => u.toLowerCase())),
      check: () => { if (j.stop) throw new Stop(); },
      progress: async (s) => { j.state = s; },
      log: (level, msg) => log(JSON.stringify({ job: j.id, level, msg: msg.replace(/u\/\S+/g, 'u/…') })),
      saveLead: async (l) => { j.leads.set(l.username.toLowerCase(), l); },
      saveSeen: async () => { j.seen = io.seen; },
      saveMap: async (m) => { j.map = m; },
    };
    try {
      const r = await runScout(io, depsFor(key), {
        cfg,
        product: (body.product as Product | null) ?? null,
        map: (body.map as ProblemMap | null) ?? null,
        gapMs: o.gapMs ?? 6000,
      });
      j.map = r.map;
      j.state = r.state;
    } catch (e) {
      if (!(e instanceof Stop)) j.error = (e as Error).message ?? String(e);
      j.state = { ...j.state, running: false, phase: 'idle', finishedAt: Date.now() };
    } finally {
      j.seen = io.seen;
      j.finishedAt = Date.now();
      if (active === j) active = null;
    }
  }

  return httpServer(async (req, res) => {
    try {
      const url = new URL(req.url ?? '/', 'http://x');
      if (req.method === 'OPTIONS') return send(res, 204, {});
      if (url.pathname === '/healthz') return send(res, 200, { ok: true, llm: !!o.llmKey });
      const auth = /^Bearer (.+)$/.exec(req.headers.authorization ?? '')?.[1] ?? '';
      if (!same(auth, o.token)) return send(res, 401, { error: 'Unauthorized' });

      for (const [id, j] of jobs) if (j.finishedAt && Date.now() - j.finishedAt > 3_600_000) jobs.delete(id); // keep an hour

      if (req.method === 'POST' && url.pathname === '/v1/scout') {
        if (active) return send(res, 409, { error: 'A scout is already running', id: active.id });
        const body = (await readBody(req)) as Record<string, unknown>;
        const key = (req.headers['x-llm-key'] as string | undefined) || o.llmKey || '';
        if (!key && !o.makeDeps) return send(res, 400, { error: 'No model key: set DEEPSEEK_API_KEY on the server or send X-Llm-Key.' });
        const j: Job = { id: randomBytes(9).toString('base64url'), state: { ...EMPTY_STATE, running: true, phase: 'starting', startedAt: Date.now() }, map: null, leads: new Map(), seen: new Set(), stop: false, finishedAt: 0 };
        jobs.set(j.id, j);
        active = j;
        void run(j, body, key);
        return send(res, 202, { id: j.id });
      }
      const m = /^\/v1\/scout\/([\w-]+)(\/stop)?$/.exec(url.pathname);
      if (m) {
        const j = jobs.get(m[1]!);
        if (!j) return send(res, 404, { error: 'No such job' });
        if (m[2] && req.method === 'POST') { j.stop = true; return send(res, 200, { ok: true }); }
        if (!m[2] && req.method === 'GET') return send(res, 200, view(j));
      }
      return send(res, 404, { error: 'Not found' });
    } catch (e) {
      const code = (e as { code?: number }).code;
      send(res, typeof code === 'number' ? code : 500, { error: (e as Error).message });
    }
  });
}

// ---------------------------------------------------------------- run as a program
const isMain = import.meta.url === new URL(process.argv[1] ?? '', 'file://').href || process.argv[1]?.endsWith('backend/server.ts');
if (isMain) {
  const token = process.env.SCOUT_TOKEN ?? '';
  const srv = createScoutServer({
    token,
    llmKey: process.env.DEEPSEEK_API_KEY,
    model: process.env.DEEPSEEK_MODEL,
    userAgent: process.env.SCOUT_USER_AGENT,
    gapMs: process.env.SCOUT_GAP_MS ? Number(process.env.SCOUT_GAP_MS) : undefined,
  });
  const port = Number(process.env.PORT ?? 8787);
  const host = process.env.HOST ?? '127.0.0.1'; // put it behind your reverse proxy (TLS) to reach it from the extension
  srv.listen(port, host, () => console.log(`scout backend on http://${host}:${port}`));
}
