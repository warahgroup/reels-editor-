import type { Env } from './env.ts';

const enc = new TextEncoder();
const hex = (b: ArrayBuffer) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, '0')).join('');
const b64 = (b: Uint8Array) => btoa(String.fromCharCode(...b));
const unb64 = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

async function hmac(secret: string, msg: string) {
  const k = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', k, enc.encode(msg)));
}

/** Compare without leaking where the strings differ. */
export async function sameSecret(a: string, b: string) {
  const [x, y] = await Promise.all([hmac('cmp', a), hmac('cmp', b)]);
  let d = 0;
  for (let i = 0; i < x.length; i++) d |= x.charCodeAt(i) ^ y.charCodeAt(i);
  return d === 0;
}

const SESSION_DAYS = 60;
// The password is part of the key, so changing it signs every device out.
const sessionKey = (env: Env) => `session:${env.ENGINE_SECRET}:${env.APP_PASSWORD}`;

export async function makeSession(env: Env) {
  const exp = Date.now() + SESSION_DAYS * 864e5;
  return { value: `${exp}.${await hmac(sessionKey(env), String(exp))}`, maxAge: SESSION_DAYS * 86400 };
}
export async function validSession(env: Env, cookie?: string) {
  if (!cookie) return false;
  const [exp, sig] = cookie.split('.');
  if (!exp || !sig || !(Number(exp) > Date.now())) return false;
  return sameSecret(sig, await hmac(sessionKey(env), exp));
}

async function vaultKey(env: Env) {
  const raw = await crypto.subtle.digest('SHA-256', enc.encode('vault:' + env.ENGINE_SECRET));
  return crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']);
}
export async function seal(env: Env, text: string) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, await vaultKey(env), enc.encode(text));
  return b64(iv) + '.' + b64(new Uint8Array(ct));
}
export async function unseal(env: Env, sealed: string) {
  const [iv, ct] = sealed.split('.');
  try {
    const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: unb64(iv) }, await vaultKey(env), unb64(ct));
    return new TextDecoder().decode(pt);
  } catch { return null; }
}
