import { useCallback, useEffect, useRef, useState } from 'react';

export class ApiError extends Error { constructor(public status: number, m: string) { super(m); } }
export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch('/api' + path, { method, headers: body === undefined ? undefined : { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch { throw new ApiError(0, 'No internet connection. Please try again.'); }
  const j = await r.json().catch(() => ({})) as { error?: string };
  if (r.status === 401 && path !== '/login') window.dispatchEvent(new Event('signed-out'));
  if (!r.ok) throw new ApiError(r.status, j.error ?? 'Something went wrong. Please try again.');
  return j as T;
}
export const raw = (id: string) => `/api/files/${id}/raw`;

/** Load once, then again every `every` ms while the tab is visible. */
export function useLoad<T>(path: string | null, every = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    if (!path) return;
    try { setData(await api<T>('GET', path)); setError(''); } catch (e) { setError((e as Error).message); }
  }, [path]);
  useEffect(() => { setData(null); setError(''); void load(); }, [load]);
  useEffect(() => {
    if (!every) return;
    const t = setInterval(() => { if (!document.hidden) void load(); }, every);
    const v = () => { if (!document.hidden) void load(); };
    document.addEventListener('visibilitychange', v);
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', v); };
  }, [load, every]);
  return { data, error, reload: load };
}

// ---------- Uploads that survive a dropped connection or a closed tab ----------
export interface Upload { key: number; file: File; kind: string; brand: string; id?: string; done: number; status: 'going' | 'waiting' | 'ready' | 'failed'; error?: string; cancelled?: boolean }
const remember = (f: File, brand: string, kind: string) => `up:${brand}:${kind}:${f.name}:${f.size}:${f.lastModified}`;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function put(url: string, blob: Blob, onBytes: (n: number) => void) {
  await new Promise<void>((ok, no) => {
    const x = new XMLHttpRequest();
    x.open('PUT', url);
    x.upload.onprogress = (e) => onBytes(e.loaded);
    x.onload = () => (x.status < 300 ? ok() : no(new ApiError(x.status, 'Upload failed.')));
    x.onerror = x.ontimeout = () => no(new ApiError(0, 'offline'));
    x.timeout = 10 * 60e3;
    x.send(blob);
  });
}
export async function upload(u: Upload, changed: () => void) {
  const mem = remember(u.file, u.brand, u.kind);
  try {
    let part = 0;
    let have = new Set<number>();
    const old = localStorage.getItem(mem);
    if (old) {
      try {
        const f = await api<{ status: string; part_size: number; parts: number[] }>('GET', '/files/' + old);
        u.id = old; part = f.part_size; have = new Set(f.parts);
        if (f.status === 'ready') { u.done = u.file.size; u.status = 'ready'; changed(); return; }
      } catch (e) { if ((e as ApiError).status !== 404) throw e; }
    }
    if (!u.id) {
      const f = await api<{ id: string; part_size: number }>('POST', '/files', { name: u.file.name, mime: u.file.type, size: u.file.size, kind: u.kind, brand_id: u.brand });
      u.id = f.id; part = f.part_size;
      localStorage.setItem(mem, f.id);
    }
    const n = Math.ceil(u.file.size / part);
    const size = (i: number) => Math.min(part, u.file.size - (i - 1) * part);
    const moving = new Map<number, number>();
    let base = [...have].reduce((a, i) => a + size(i), 0);
    const show = () => { u.done = base + [...moving.values()].reduce((a, b) => a + b, 0); changed(); };
    const todo = Array.from({ length: n }, (_, i) => i + 1).filter((i) => !have.has(i));
    show();
    const worker = async () => {
      for (let i = todo.shift(); i; i = todo.shift()) {
        for (let tries = 0; ; tries++) {
          if (u.cancelled) return;
          try {
            await put(`/api/files/${u.id}/parts/${i}`, u.file.slice((i - 1) * part, i * part), (b) => { moving.set(i!, b); show(); });
            moving.delete(i); base += size(i); u.status = 'going'; show();
            break;
          } catch (e) {
            moving.delete(i);
            const s = (e as ApiError).status;
            if ((s >= 400 && s < 500 && s !== 429) || tries > 40) throw e;
            u.status = 'waiting'; show(); // offline: keep trying
            await sleep(Math.min(15000, 1000 * 2 ** Math.min(tries, 4)));
          }
        }
      }
    };
    await Promise.all([worker(), worker(), worker()]);
    if (u.cancelled) return;
    await api('POST', `/files/${u.id}/complete`);
    u.done = u.file.size; u.status = 'ready';
  } catch (e) { u.status = 'failed'; u.error = (e as Error).message; }
  changed();
}
/** A finished job must not reuse the same remembered upload if the file was deleted, so forget on remove. */
export const forgetUpload = (u: Upload) => localStorage.removeItem(remember(u.file, u.brand, u.kind));

// ---------- Tiny router ----------
export function go(to: string) { history.pushState(null, '', to); window.dispatchEvent(new PopStateEvent('popstate')); scrollTo(0, 0); }
export function usePath() {
  const [p, set] = useState(location.pathname);
  useEffect(() => { const f = () => set(location.pathname); addEventListener('popstate', f); return () => removeEventListener('popstate', f); }, []);
  return p;
}
export function useLatest<T>(v: T) { const r = useRef(v); r.current = v; return r; }
export const secs = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
export const mb = (n: number) => (n > 1e9 ? (n / 1e9).toFixed(1) + ' GB' : Math.max(0.1, n / 1e6).toFixed(n > 1e7 ? 0 : 1) + ' MB');
export const day = (t: number) => new Date(t).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
