import { useEffect, useRef, useState, type ReactNode } from 'react';
import { go, secs } from './api.ts';

export const Link = ({ to, children, className, ...r }: { to: string; children: ReactNode; className?: string } & Record<string, unknown>) => (
  <a href={to} className={className} onClick={(e) => { if (!e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); go(to); } }} {...r}>{children}</a>
);
export function Act({ children, run, kind = '', disabled, confirm }: { children: ReactNode; run: () => Promise<unknown> | void; kind?: string; disabled?: boolean; confirm?: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [sure, setSure] = useState(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const go1 = async () => {
    if (confirm && !sure) { setSure(true); setTimeout(() => alive.current && setSure(false), 4000); return; }
    setBusy(true); setErr(''); setSure(false);
    try { await run(); } catch (e) { if (alive.current) setErr((e as Error).message); }
    if (alive.current) setBusy(false);
  };
  return <span className="act"><button type="button" className={`btn ${kind}`} disabled={disabled || busy} onClick={go1}>{busy ? 'Please wait…' : sure ? confirm : children}</button>{err && <span className="err" role="alert">{err}</span>}</span>;
}
export const Field = ({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) => <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
export const Note = ({ tone = '', children }: { tone?: string; children: ReactNode }) => <div className={`note ${tone}`} role={tone === 'bad' ? 'alert' : undefined}>{children}</div>;

const WORDS: Record<string, [string, string]> = {
  queued: ['In line', ''], running: ['Working', 'busy'], waiting: ['Needs your yes', 'you'], done: ['Finished', 'ok'], failed: ['Stopped', 'bad'], paused_cap: ['At cost limit', 'bad'], cancelled: ['Cancelled', ''],
};
export const Status = ({ s }: { s: string }) => <span className={`status ${WORDS[s]?.[1] ?? ''}`}>{WORDS[s]?.[0] ?? s}</span>;

export function Clip({ id, label, poster }: { id: string; label: string; poster?: string }) {
  return <video className="clip" src={`/api/files/${id}/raw`} poster={poster} controls playsInline preload="metadata" loop aria-label={label} />;
}
export const Loading = ({ error }: { error?: string }) => (error ? <Note tone="bad">{error}</Note> : <p className="muted pad">Loading…</p>);
export const Time = ({ s, e }: { s: number; e?: number }) => <span className="time">{secs(s)}{e ? `–${secs(e)}` : ''}</span>;
