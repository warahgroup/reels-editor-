export interface Env {
  DB: D1Database;
  BUCKET: R2Bucket;
  ASSETS: Fetcher;
  APP_PASSWORD: string;
  /** Shared with the engine. Also the root key for sessions and stored API keys. */
  ENGINE_SECRET: string;
  /** URL that starts an engine run. Set by the deploy script. */
  ENGINE_URL?: string;
  /** Overridden only by tests. */
  GEMINI_BASE?: string;
}
export const now = () => Date.now();
export const uid = (p: string) => p + '_' + crypto.randomUUID().replace(/-/g, '').slice(0, 20);
export const parse = <T>(s: string | null | undefined, d: T): T => {
  if (!s) return d;
  try { return JSON.parse(s) as T; } catch { return d; }
};
