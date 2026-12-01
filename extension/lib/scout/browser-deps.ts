// The scout's dependencies inside the extension: the user's DeepSeek key, and Reddit read WITHOUT their login.
import { chatJson } from '../llm';
import { anonymousReddit } from './anon';
import { sleepMs, type Deps } from './deps';

export const browserDeps: Deps = {
  llm: (o) => chatJson(o),
  rj: anonymousReddit(),
  sleep: sleepMs,
  now: () => Date.now(),
};
