import { now, parse, uid, type Env } from './env.ts';
import { notify } from './push.ts';
import { STAGES, APPROVAL_TITLES, type Approval } from '../shared/cast.ts';

export interface Job {
  id: string; brand_id: string; title: string; status: string; stage: string; approval: Approval | null; input: string;
  cap_inr: number; spent_usd: number; demo: number; error: string | null; run_id: string | null; attempts: number;
  queued_at: number | null; heartbeat_at: number | null; created_at: number; updated_at: number;
}
const STUCK_MS = 15 * 60e3;
const MAX_ATTEMPTS = 3;

export const getJob = (env: Env, id: string) => env.DB.prepare('SELECT * FROM jobs WHERE id=?').bind(id).first<Job>();

export async function getDoc<T>(env: Env, job: string, key: string, d: T): Promise<T> {
  const r = await env.DB.prepare('SELECT json FROM docs WHERE job_id=? AND key=?').bind(job, key).first<{ json: string }>();
  return parse(r?.json, d);
}
export const putDoc = (env: Env, job: string, key: string, value: unknown) =>
  env.DB.prepare('INSERT INTO docs(job_id,key,json,updated_at) VALUES(?,?,?,?) ON CONFLICT(job_id,key) DO UPDATE SET json=excluded.json, updated_at=excluded.updated_at')
    .bind(job, key, JSON.stringify(value), now());

export async function enqueue(env: Env, id: string) {
  await env.DB.prepare("UPDATE jobs SET status='queued', approval=NULL, error=NULL, attempts=0, queued_at=?, updated_at=? WHERE id=?")
    .bind(now(), now(), id).run();
}

export async function savedOrigin(env: Env) {
  return (await env.DB.prepare("SELECT value FROM settings WHERE key='origin'").first<{ value: string }>())?.value ?? '';
}

/** Start the oldest waiting job if nothing is running. Safe to call any time. */
export async function dispatch(env: Env, origin: string) {
  if (!env.ENGINE_URL || !origin) return;
  const next = await env.DB.prepare("SELECT id FROM jobs WHERE status='queued' ORDER BY queued_at LIMIT 1").first<{ id: string }>();
  if (!next) return;
  const run = uid('run');
  const t = now();
  const claim = await env.DB.prepare(
    "UPDATE jobs SET status='running', run_id=?, heartbeat_at=?, updated_at=?, attempts=attempts+1, error=NULL WHERE id=? AND status='queued' AND NOT EXISTS (SELECT 1 FROM jobs WHERE status='running')",
  ).bind(run, t, t, next.id).run();
  if (!claim.meta.changes) return;
  let problem = '';
  try {
    const r = await fetch(env.ENGINE_URL, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-engine-secret': env.ENGINE_SECRET },
      body: JSON.stringify({ job_id: next.id, run_id: run, base_url: origin }),
    });
    if (!r.ok) problem = `The video engine answered with an error (${r.status}).`;
  } catch { problem = 'The video engine could not be reached.'; }
  if (problem) {
    // Back in the queue; the 5-minute timer tries again, up to the attempt limit.
    await env.DB.prepare(`UPDATE jobs SET status=CASE WHEN attempts>=${MAX_ATTEMPTS} THEN 'failed' ELSE 'queued' END, error=?, updated_at=? WHERE id=? AND run_id=?`)
      .bind(problem, now(), next.id, run).run();
  }
}

/** Runs every 5 minutes: a job whose engine died goes back in the queue and resumes from its last finished stage. */
export async function rescue(env: Env) {
  const { results } = await env.DB.prepare("SELECT * FROM jobs WHERE status='running' AND heartbeat_at<?").bind(now() - STUCK_MS).all<Job>();
  for (const j of results) {
    const dead = j.attempts >= MAX_ATTEMPTS;
    await env.DB.batch([
      env.DB.prepare('UPDATE jobs SET status=?, run_id=NULL, error=?, updated_at=? WHERE id=? AND run_id=?')
        .bind(dead ? 'failed' : 'queued', dead ? 'The engine stopped 3 times at this step. Press Retry to try again.' : null, now(), j.id, j.run_id),
      env.DB.prepare('DELETE FROM agent_state WHERE job_id=?').bind(j.id),
    ]);
    if (dead) await notify(env, await savedOrigin(env), { title: 'A job stopped', body: j.title, url: `/jobs/${j.id}` });
  }
}

interface Sync {
  run_id: string;
  events?: { ts?: number; kind: string; agent?: string; to?: string; short?: string; full?: string }[];
  agents?: { agent: string; state: string; topic?: string }[];
  costs?: { step?: string; provider?: string; detail?: string; usd: number }[];
  docs?: Record<string, unknown>;
  stage?: string;
  finish?: { status: 'waiting' | 'done' | 'failed' | 'paused_cap'; approval?: Approval; error?: string };
}

/** The engine's one write call. Returns ok:false when this run is no longer the job's owner. */
export async function sync(env: Env, origin: string, id: string, b: Sync, after: (p: Promise<unknown>) => void) {
  const job = await getJob(env, id);
  if (!job || job.run_id !== b.run_id || job.status !== 'running') return { ok: false, reason: job?.status ?? 'missing' };
  const t = now();
  const q: D1PreparedStatement[] = [];
  for (const [k, v] of Object.entries(b.docs ?? {})) q.push(putDoc(env, id, k, v));
  for (const e of b.events ?? []) {
    q.push(env.DB.prepare('INSERT INTO events(job_id,ts,kind,agent,to_agent,short,full) VALUES(?,?,?,?,?,?,?)')
      .bind(id, e.ts ?? t, e.kind, e.agent ?? null, e.to ?? null, (e.short ?? '').slice(0, 200), (e.full ?? '').slice(0, 6000)));
  }
  for (const a of b.agents ?? []) {
    q.push(env.DB.prepare('INSERT INTO agent_state(job_id,agent,state,topic,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(job_id,agent) DO UPDATE SET state=excluded.state, topic=excluded.topic, updated_at=excluded.updated_at')
      .bind(id, a.agent, a.state, (a.topic ?? '').slice(0, 80), t));
  }
  let add = 0;
  for (const c of b.costs ?? []) {
    const usd = Math.max(0, Number(c.usd) || 0);
    add += usd;
    q.push(env.DB.prepare('INSERT INTO costs(job_id,ts,step,provider,detail,usd) VALUES(?,?,?,?,?,?)').bind(id, t, c.step ?? '', c.provider ?? '', c.detail ?? '', usd));
  }
  const f = b.finish;
  q.push(env.DB.prepare('UPDATE jobs SET spent_usd=spent_usd+?, stage=COALESCE(?,stage), heartbeat_at=?, updated_at=?, status=?, approval=?, error=? WHERE id=? AND run_id=?')
    .bind(add, b.stage ?? null, t, t, f?.status ?? 'running', f?.approval ?? null, f?.error ?? null, id, b.run_id));
  if (f) q.push(env.DB.prepare('DELETE FROM agent_state WHERE job_id=?').bind(id));
  await env.DB.batch(q);
  if (f) {
    const text = {
      waiting: `Krishnan needs your yes: ${f.approval ? APPROVAL_TITLES[f.approval] : ''}`,
      done: 'Your 3 reels are ready', failed: 'The job stopped and needs a look', paused_cap: 'The job paused at its cost limit',
    }[f.status];
    after(notify(env, origin, { title: text, body: job.title, url: `/jobs/${id}` }).then(() => dispatch(env, origin)));
  }
  return { ok: true, spent_usd: job.spent_usd + add, cap_inr: job.cap_inr };
}

export function stageLabel(id: string) {
  if (id === 'fix') return 'Fixing a reel';
  return STAGES.find((s) => s.id === id)?.label ?? (id === 'queued' ? 'Waiting in line' : id);
}
