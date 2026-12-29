import type { Env } from './env.ts';
import { seal, unseal } from './crypto.ts';

export const KEY_NAMES = ['GEMINI_API_KEY', 'OPENROUTER_API_KEY', 'PEXELS_API_KEY', 'PIXABAY_API_KEY'] as const;
export type KeyName = (typeof KEY_NAMES)[number];

export const DEFAULTS = {
  cap_inr: 600,
  usd_inr: 96,
  mode: 'normal' as 'normal' | 'cheap',
  ai_images: true,
  notify: true,
  model_watch: 'gemini-3.8-flash',
  model_brain: 'gemini-3.1-pro-preview',
  model_lite: 'gemini-3.5-flash-lite',
  model_text: 'deepseek/deepseek-v4-flash:free, z-ai/glm-5.3:free, openrouter/free',
  model_image: 'gemini-nano-banana-2.1',
};
export type Settings = typeof DEFAULTS;

export async function getSettings(env: Env): Promise<Settings> {
  const r = await env.DB.prepare("SELECT value FROM settings WHERE key='app'").first<{ value: string }>();
  return { ...DEFAULTS, ...(r ? JSON.parse(r.value) : {}) };
}
export async function saveSettings(env: Env, patch: Record<string, unknown>) {
  const cur = await getSettings(env) as Record<string, unknown>;
  for (const [k, d] of Object.entries(DEFAULTS)) {
    if (!(k in patch)) continue;
    let v = patch[k];
    if (typeof d === 'number') { v = Number(v); if (!(Number.isFinite(v as number) && (v as number) > 0)) continue; }
    if (typeof d === 'boolean') v = Boolean(v);
    if (typeof d === 'string') { v = String(v).trim(); if (!v) continue; }
    cur[k] = v;
  }
  if (cur.mode !== 'cheap') cur.mode = 'normal';
  await put(env, 'app', JSON.stringify(cur));
  return cur as Settings;
}
export async function put(env: Env, key: string, value: string) {
  await env.DB.prepare('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value').bind(key, value).run();
}
export async function setKey(env: Env, name: KeyName, value: string) {
  if (!value) return void (await env.DB.prepare('DELETE FROM settings WHERE key=?').bind('key:' + name).run());
  await put(env, 'key:' + name, await seal(env, value));
}
export async function getKeys(env: Env): Promise<Partial<Record<KeyName, string>>> {
  const { results } = await env.DB.prepare("SELECT key,value FROM settings WHERE key LIKE 'key:%'").all<{ key: string; value: string }>();
  const out: Partial<Record<KeyName, string>> = {};
  for (const r of results) {
    const v = await unseal(env, r.value);
    if (v) out[r.key.slice(4) as KeyName] = v;
  }
  return out;
}

/** Ask the provider whether a key works. Returns a plain sentence for the settings screen. */
export async function testKey(env: Env, name: KeyName, key: string): Promise<{ ok: boolean; message: string }> {
  const gem = env.GEMINI_BASE ?? 'https://generativelanguage.googleapis.com';
  const s = await getSettings(env);
  try {
    if (name === 'GEMINI_API_KEY') {
      const ask = (model: string) => fetch(`${gem}/v1beta/models/${model}:generateContent`, {
        method: 'POST', headers: { 'content-type': 'application/json', 'x-goog-api-key': key },
        body: JSON.stringify({ contents: [{ role: 'user', parts: [{ text: 'Reply with OK' }] }] }),
      });
      const r = await ask(s.model_lite);
      if (!r.ok) return { ok: false, message: `Gemini refused the key (${r.status}). ${parseErr(await r.text())}` };
      // A key on the free plan works for the small model but not for the ones that watch video and plan.
      for (const m of new Set([s.model_watch, s.model_brain])) {
        const t = await ask(m);
        if (!t.ok) return { ok: true, message: `Key saved, but it cannot use ${m} (${t.status}). ${t.status === 429 ? 'Turn on billing in Google AI Studio, or jobs will stop at the first AI step.' : parseErr(await t.text())}` };
      }
      return { ok: true, message: 'Gemini key works for every model the team uses.' };
    }
    const req: Record<string, [string, RequestInit]> = {
      OPENROUTER_API_KEY: ['https://openrouter.ai/api/v1/key', { headers: { authorization: 'Bearer ' + key } }],
      PEXELS_API_KEY: ['https://api.pexels.com/v1/search?query=wall&per_page=1', { headers: { authorization: key } }],
      PIXABAY_API_KEY: ['https://pixabay.com/api/?q=wall&per_page=3&key=' + encodeURIComponent(key), {}],
    };
    const r = await fetch(...req[name]);
    return r.ok ? { ok: true, message: 'Key works.' } : { ok: false, message: `The service refused the key (${r.status}).` };
  } catch {
    return { ok: false, message: 'Could not reach the service. Try again in a minute.' };
  }
}
const parseErr = (t: string) => { try { return String(JSON.parse(t).error?.message ?? '').slice(0, 200); } catch { return ''; } };
