// Client for the scout backend (backend/server.ts). The backend finds people without any Reddit login and returns them as leads.
import type { Lead, ProblemMap, Product, ScoutConfig, ScoutState } from '../types';

export interface JobRequest {
  cfg: ScoutConfig;
  product: Product | null;
  map: ProblemMap | null;
  known: string[]; // usernames to skip (already leads or messaged)
  seen: string[]; // post/comment ids already read
}

export interface JobView {
  id: string;
  state: ScoutState;
  map: ProblemMap | null;
  leads: Lead[]; // everything found so far, messages included once written
  seen: string[]; // ids read (complete once the job has finished)
  error?: string;
}

const base = (url: string) => url.replace(/\/+$/, '');

async function call<T>(url: string, token: string, path: string, init: { method?: string; body?: unknown; llmKey?: string } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(base(url) + path, {
      method: init.method ?? 'GET',
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init.llmKey ? { 'X-Llm-Key': init.llmKey } : {}),
      },
      body: init.body ? JSON.stringify(init.body) : undefined,
    });
  } catch (e) {
    throw new Error(`Could not reach the scout backend (${(e as Error).message}). Check the address in Settings.`);
  }
  if (res.status === 401) throw new Error('The scout backend rejected the token. Check it in Settings.');
  if (res.status === 409) throw new Error('The backend is already running a scout. Wait for it to finish.');
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((j as { error?: string }).error ?? `Scout backend error ${res.status}`);
  return j as T;
}

export const startJob = (url: string, token: string, req: JobRequest, llmKey: string) =>
  call<{ id: string }>(url, token, '/v1/scout', { method: 'POST', body: req, llmKey });
export const getJob = (url: string, token: string, id: string) => call<JobView>(url, token, `/v1/scout/${encodeURIComponent(id)}`);
export const stopJob = (url: string, token: string, id: string) => call<{ ok: boolean }>(url, token, `/v1/scout/${encodeURIComponent(id)}/stop`, { method: 'POST', body: {} });
export const health = (url: string, token: string) => call<{ ok: boolean; llm: boolean }>(url, token, '/healthz');

/** For the Settings "Test" button: is the address reachable, is the token accepted, and does the server have its own model key. */
export async function checkBackend(url: string, token: string): Promise<{ llm: boolean }> {
  const h = await health(url, token);
  // /healthz is open; an unknown job id answers 404 only to a valid token (401 otherwise, which call() turns into an error)
  await call(url, token, '/v1/scout/ping').catch((e: Error) => {
    if (!/No such job/.test(e.message)) throw e;
  });
  return { llm: h.llm };
}
