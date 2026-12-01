// Everything the scout needs from the outside world, in one object, so the extension, the backend and the tests can each supply their own.
export interface LlmCall {
  system: string;
  user: string;
  maxTokens?: number;
  temperature?: number;
}

export interface Deps {
  llm: <T>(o: LlmCall) => Promise<T>;
  /** GET a public Reddit JSON path like /r/x/search.json?q=y. Throws Error(status) on a non-2xx. */
  rj: (path: string) => Promise<any>;
  sleep: (ms: number) => Promise<void>;
  now: () => number;
}

export const clip = (s: string, n: number) => (s.length > n ? s.slice(0, n) + '…' : s);
export const sleepMs = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
