import { buildPushPayload, type PushSubscription } from '@block65/webcrypto-web-push';
import type { Env } from './env.ts';
import { getSettings, put } from './settings.ts';
import { seal, unseal } from './crypto.ts';

const b64url = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

/** Push keys are made once, on first use, so there is nothing to register. */
export async function vapid(env: Env) {
  const row = await env.DB.prepare("SELECT value FROM settings WHERE key='vapid'").first<{ value: string }>();
  if (row) {
    const { pub, priv } = JSON.parse(row.value);
    const p = await unseal(env, priv);
    if (p) return { publicKey: pub as string, privateKey: p };
  }
  const kp = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']) as CryptoKeyPair;
  const publicKey = b64url(await crypto.subtle.exportKey('raw', kp.publicKey) as ArrayBuffer);
  const privateKey = (await crypto.subtle.exportKey('jwk', kp.privateKey) as JsonWebKey).d!;
  await put(env, 'vapid', JSON.stringify({ pub: publicKey, priv: await seal(env, privateKey) }));
  return { publicKey, privateKey };
}

export async function notify(env: Env, origin: string, msg: { title: string; body: string; url: string }) {
  if (!(await getSettings(env)).notify) return;
  const { results } = await env.DB.prepare('SELECT endpoint,json FROM push_subs').all<{ endpoint: string; json: string }>();
  if (!results.length) return;
  const keys = { subject: origin.startsWith('https') ? origin : 'https://example.com', ...(await vapid(env)) };
  await Promise.all(results.map(async (s) => {
    try {
      const init = await buildPushPayload({ data: JSON.stringify(msg), options: { ttl: 86400, urgency: 'high' } }, JSON.parse(s.json) as PushSubscription, keys);
      const r = await fetch(s.endpoint, init as RequestInit);
      if (r.status === 404 || r.status === 410) await env.DB.prepare('DELETE FROM push_subs WHERE endpoint=?').bind(s.endpoint).run();
    } catch (e) { console.warn('push failed', String(e)); }
  }));
}
