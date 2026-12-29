import { Hono, type Context } from 'hono';
import { getCookie, setCookie, deleteCookie } from 'hono/cookie';
import { now, parse, uid, type Env } from './env.ts';
import { makeSession, sameSecret, validSession } from './crypto.ts';
import { getKeys, getSettings, KEY_NAMES, put, saveSettings, setKey, testKey, type KeyName } from './settings.ts';
import { dispatch, enqueue, getDoc, getJob, putDoc, rescue, savedOrigin, stageLabel, sync, type Job } from './jobs.ts';
import { fileOut, files, getFile, type FileRow } from './files.ts';
import { askBrain, focusJob, playbook, trendScout } from './brain.ts';
import { vapid } from './push.ts';
import { PRICES } from '../shared/prices.ts';
import { APPROVAL_TITLES, STAGES, type Approval } from '../shared/cast.ts';

type C = Context<{ Bindings: Env }>;
const app = new Hono<{ Bindings: Env }>();
const originOf = (c: C) => new URL(c.req.url).origin;
const later = (c: C, p: Promise<unknown>) => c.executionCtx.waitUntil(p);

app.onError((e, c) => { console.error(e); return c.json({ error: 'Something went wrong on the server. Please try again.' }, 500); });
app.use('*', async (c, next) => {
  await next();
  if (!c.res.headers.has('referrer-policy')) { try { c.res.headers.set('referrer-policy', 'no-referrer'); } catch { /* immutable */ } }
});

// ---------- Login ----------
app.post('/api/login', async (c) => {
  const ip = c.req.header('cf-connecting-ip') ?? 'local';
  const { password } = await c.req.json<{ password: string }>();
  const since = now() - 15 * 60e3;
  await c.env.DB.prepare('DELETE FROM login_tries WHERE ts<?').bind(since).run();
  const n = await c.env.DB.prepare('SELECT COUNT(*) n FROM login_tries WHERE ip=?').bind(ip).first<{ n: number }>();
  if ((n?.n ?? 0) >= 8) return c.json({ error: 'Too many tries. Wait 15 minutes.' }, 429);
  if (!c.env.APP_PASSWORD || !(await sameSecret(String(password ?? ''), c.env.APP_PASSWORD))) {
    await c.env.DB.prepare('INSERT INTO login_tries(ip,ts) VALUES(?,?)').bind(ip, now()).run();
    return c.json({ error: 'That password is not right.' }, 401);
  }
  const s = await makeSession(c.env);
  setCookie(c, 'sabha', s.value, { httpOnly: true, secure: originOf(c).startsWith('https'), sameSite: 'Strict', path: '/', maxAge: s.maxAge });
  await put(c.env, 'origin', originOf(c));
  return c.json({ ok: true });
});
app.post('/api/logout', (c) => { deleteCookie(c, 'sabha', { path: '/' }); return c.json({ ok: true }); });

// ---------- Watch-only office link ----------
interface OfficeEvent { id: number; ts: number; kind: string; agent: string | null; to_agent: string | null; short: string | null; full: string | null }
async function office(env: Env, after: number, owner: boolean, jobId?: string) {
  const job = jobId ? await getJob(env, jobId) : await focusJob(env);
  if (!job) return { job: null, agents: [], events: [], last: 0 };
  const [ag, ev] = await env.DB.batch([
    env.DB.prepare('SELECT agent,state,topic FROM agent_state WHERE job_id=?').bind(job.id),
    // First load gets only the recent past, so the office does not replay the whole job.
    after > 0
      ? env.DB.prepare('SELECT * FROM events WHERE job_id=? AND id>? ORDER BY id LIMIT 200').bind(job.id, after)
      : env.DB.prepare('SELECT * FROM (SELECT * FROM events WHERE job_id=? ORDER BY id DESC LIMIT 60) ORDER BY id').bind(job.id),
  ]);
  const events = (ev.results as OfficeEvent[]).filter((e) => owner || e.kind !== 'log').map((e) => ({
    id: e.id, ts: e.ts, kind: e.kind, agent: e.agent, to: e.to_agent, short: e.short, // Meeting members are only agent ids; every other full text stays with the owner.
    ...(owner || e.kind === 'meeting_start' ? { full: e.full } : {}),
  }));
  const step = STAGES.findIndex((s) => s.id === job.stage);
  let screen: string | null = null;
  if (owner) {
    const f = await env.DB.prepare("SELECT id FROM files WHERE job_id=? AND kind IN ('reel','teaser','preview') AND status='ready' ORDER BY CASE kind WHEN 'reel' THEN 0 WHEN 'teaser' THEN 1 ELSE 2 END, created_at DESC LIMIT 1").bind(job.id).first<{ id: string }>();
    screen = f?.id ?? null;
  }
  return {
    job: {
      ref: owner ? job.id : job.id.slice(-6), title: owner ? job.title : 'A reel job', status: job.status, stage: job.stage,
      label: stageLabel(job.stage), step: step + 1, steps: STAGES.length, approval: job.approval, screen,
      ...(owner ? { spent_usd: job.spent_usd, cap_inr: job.cap_inr, demo: !!job.demo } : {}),
    },
    agents: ag.results, events, last: (ev.results as OfficeEvent[]).at(-1)?.id ?? after,
  };
}
app.get('/api/share/:token/office', async (c) => {
  const s = await c.env.DB.prepare('SELECT token FROM shares WHERE token=? AND revoked=0').bind(c.req.param('token')).first();
  if (!s) return c.json({ error: 'This link is no longer active.' }, 404);
  return c.json(await office(c.env, Number(c.req.query('after')) || 0, false));
});

// ---------- Everything below needs the owner's login ----------
app.use('/api/*', async (c, next) => {
  if (!(await validSession(c.env, getCookie(c, 'sabha')))) return c.json({ error: 'Please log in.' }, 401);
  await next();
});
app.route('/api/files', files);

app.get('/api/me', async (c) => {
  const [s, keys] = await Promise.all([getSettings(c.env), getKeys(c.env)]);
  return c.json({ settings: s, keys: Object.fromEntries(KEY_NAMES.map((k) => [k, k in keys])), engine: !!c.env.ENGINE_URL });
});
app.put('/api/settings', async (c) => c.json(await saveSettings(c.env, await c.req.json())));
app.put('/api/keys/:name', async (c) => {
  const name = c.req.param('name') as KeyName;
  if (!KEY_NAMES.includes(name)) return c.json({ error: 'Unknown key.' }, 400);
  const value = String((await c.req.json<{ value: string }>()).value ?? '').trim();
  if (!value) { await setKey(c.env, name, ''); return c.json({ ok: true, message: 'Key removed.' }); }
  const t = await testKey(c.env, name, value);
  if (t.ok) await setKey(c.env, name, value);
  return c.json(t);
});

app.get('/api/office', async (c) => c.json(await office(c.env, Number(c.req.query('after')) || 0, true, c.req.query('job'))));
app.get('/api/brain', async (c) => {
  const { results } = await c.env.DB.prepare('SELECT id,role,text,ts FROM chats ORDER BY id DESC LIMIT 40').all();
  return c.json(results.reverse());
});
app.post('/api/brain', async (c) => {
  const b = await c.req.json<{ text: string; job_id?: string }>();
  const text = String(b.text ?? '').trim().slice(0, 2000);
  if (!text) return c.json({ error: 'Type a message first.' }, 400);
  return c.json(await askBrain(c.env, text, b.job_id));
});

app.get('/api/shares', async (c) => c.json((await c.env.DB.prepare('SELECT * FROM shares WHERE revoked=0 ORDER BY created_at DESC').all()).results));
app.post('/api/shares', async (c) => {
  const { label } = await c.req.json<{ label: string }>();
  const token = uid('w').slice(2) + uid('w').slice(2, 14);
  await c.env.DB.prepare('INSERT INTO shares(token,label,created_at) VALUES(?,?,?)').bind(token, String(label || 'Office link').slice(0, 60), now()).run();
  return c.json({ token });
});
app.delete('/api/shares/:token', async (c) => { await c.env.DB.prepare('UPDATE shares SET revoked=1 WHERE token=?').bind(c.req.param('token')).run(); return c.json({ ok: true }); });

app.get('/api/push', async (c) => c.json({ key: (await vapid(c.env)).publicKey }));
app.post('/api/push', async (c) => {
  const sub = await c.req.json<{ endpoint: string }>();
  if (!/^https:\/\//.test(sub.endpoint ?? '')) return c.json({ error: 'Bad subscription.' }, 400);
  await c.env.DB.prepare('INSERT OR REPLACE INTO push_subs(endpoint,json,created_at) VALUES(?,?,?)').bind(sub.endpoint, JSON.stringify(sub), now()).run();
  return c.json({ ok: true });
});

app.get('/api/playbook', async (c) => c.json(await playbook(c.env)));
app.post('/api/playbook/refresh', async (c) => c.json(await trendScout(c.env)));

// Brands
interface BrandRow { id: string; name: string; kit: string; style: string | null; grade: string | null; created_at: number }
const brandOut = (b: BrandRow) => ({ id: b.id, name: b.name, kit: parse(b.kit, {}), style: parse(b.style, null), grade: parse(b.grade, null), created_at: b.created_at });
app.get('/api/brands', async (c) => c.json((await c.env.DB.prepare('SELECT * FROM brands WHERE archived=0 ORDER BY name').all<BrandRow>()).results.map(brandOut)));
app.post('/api/brands', async (c) => {
  const b = await c.req.json<{ name: string; kit?: object }>();
  if (!b.name?.trim()) return c.json({ error: 'Give the brand a name.' }, 400);
  const id = uid('b');
  await c.env.DB.prepare('INSERT INTO brands(id,name,kit,created_at) VALUES(?,?,?,?)').bind(id, b.name.trim().slice(0, 80), JSON.stringify(b.kit ?? {}), now()).run();
  return c.json({ id });
});
app.get('/api/brands/:id', async (c) => {
  const id = c.req.param('id');
  const b = await c.env.DB.prepare('SELECT * FROM brands WHERE id=?').bind(id).first<BrandRow>();
  if (!b) return c.json({ error: 'Brand not found.' }, 404);
  const [f, t, j] = await c.env.DB.batch([
    c.env.DB.prepare("SELECT * FROM files WHERE brand_id=? AND status='ready' AND kind IN ('footage','music','logo','sample','reel') ORDER BY created_at DESC LIMIT 200").bind(id),
    c.env.DB.prepare('SELECT id,kind,text,ts FROM taste WHERE brand_id=? ORDER BY id DESC LIMIT 60').bind(id),
    c.env.DB.prepare('SELECT id,title,status,stage,created_at FROM jobs WHERE brand_id=? ORDER BY created_at DESC LIMIT 50').bind(id),
  ]);
  return c.json({ ...brandOut(b), files: (f.results as unknown as FileRow[]).map(fileOut), taste: t.results, jobs: j.results });
});
app.put('/api/brands/:id', async (c) => {
  const b = await c.req.json<{ name?: string; kit?: object; clear_style?: boolean }>();
  await c.env.DB.prepare(`UPDATE brands SET name=COALESCE(?,name), kit=COALESCE(?,kit)${b.clear_style ? ', style=NULL, grade=NULL' : ''} WHERE id=?`)
    .bind(b.name?.trim() || null, b.kit ? JSON.stringify(b.kit) : null, c.req.param('id')).run();
  return c.json({ ok: true });
});
app.delete('/api/taste/:id', async (c) => { await c.env.DB.prepare('DELETE FROM taste WHERE id=?').bind(c.req.param('id')).run(); return c.json({ ok: true }); });
app.delete('/api/brands/:id', async (c) => { await c.env.DB.prepare('UPDATE brands SET archived=1 WHERE id=?').bind(c.req.param('id')).run(); return c.json({ ok: true }); });

// Jobs
export interface JobInput {
  footage: string[]; voice: string[]; music: string[]; samples: string[]; beat?: string[]; prompt: string;
  festival: { on: boolean; name: string; elements: string }; mode: 'normal' | 'cheap'; captions: boolean;
}
const jobOut = (j: Job) => ({ ...j, input: parse(j.input, {}), label: stageLabel(j.stage), demo: !!j.demo, run_id: undefined });
app.get('/api/jobs', async (c) => {
  const { results } = await c.env.DB.prepare('SELECT j.*, b.name brand FROM jobs j JOIN brands b ON b.id=j.brand_id ORDER BY j.created_at DESC LIMIT 100').all<Job & { brand: string }>();
  return c.json(results.map((j) => ({ ...jobOut(j), brand: j.brand })));
});
app.post('/api/jobs', async (c) => {
  const b = await c.req.json<{ brand_id: string; title: string; input: JobInput; cap_inr?: number }>();
  const i = b.input;
  if (!i?.voice?.length) return c.json({ error: 'Add a voiceover. It decides how long the reel is.' }, 400);
  if (!i?.footage?.length) return c.json({ error: 'Add at least one footage file.' }, 400);
  const brand = await c.env.DB.prepare('SELECT id,name FROM brands WHERE id=?').bind(b.brand_id).first<BrandRow>();
  if (!brand) return c.json({ error: 'Pick a brand.' }, 400);
  const ids = [...i.footage, ...i.voice, ...(i.music ?? []), ...(i.samples ?? []), ...(i.beat ?? [])];
  const { results } = await c.env.DB.prepare(`SELECT id,brand_id FROM files WHERE status='ready' AND id IN (${ids.map(() => '?').join(',')})`).bind(...ids).all<FileRow>();
  if (new Set(results.map((r) => r.id)).size !== new Set(ids).size) return c.json({ error: 'Some files have not finished uploading.' }, 409);
  if (results.some((r) => r.brand_id !== brand.id)) return c.json({ error: 'A file belongs to another brand.' }, 400);
  const s = await getSettings(c.env);
  const id = uid('j');
  const demo = (await getKeys(c.env)).GEMINI_API_KEY ? 0 : 1;
  const cap = Number(b.cap_inr) > 0 ? Number(b.cap_inr) : s.cap_inr;
  const t = now();
  await c.env.DB.batch([
    c.env.DB.prepare("INSERT INTO jobs(id,brand_id,title,status,input,cap_inr,demo,queued_at,created_at,updated_at) VALUES(?,?,?,'queued',?,?,?,?,?,?)")
      .bind(id, brand.id, (b.title?.trim() || `${brand.name} reel`).slice(0, 120), JSON.stringify(i), cap, demo, t, t, t),
    ...results.map((r) => c.env.DB.prepare('UPDATE files SET job_id=COALESCE(job_id,?) WHERE id=?').bind(id, r.id)),
  ]);
  await put(c.env, 'origin', originOf(c));
  later(c, dispatch(c.env, originOf(c)));
  return c.json({ id });
});
app.get('/api/jobs/:id', async (c) => {
  const j = await getJob(c.env, c.req.param('id'));
  if (!j) return c.json({ error: 'Job not found.' }, 404);
  const [d, f, k, b, r] = await c.env.DB.batch([
    c.env.DB.prepare("SELECT key,json FROM docs WHERE job_id=? AND key IN ('view_audio','view_ideas','plan_view','view_teaser','checks','extras','state','brief','results','brain_notes')").bind(j.id),
    c.env.DB.prepare("SELECT * FROM files WHERE job_id=? AND status='ready' ORDER BY created_at").bind(j.id),
    c.env.DB.prepare('SELECT step,provider,SUM(usd) usd FROM costs WHERE job_id=? GROUP BY step,provider ORDER BY MIN(id)').bind(j.id),
    c.env.DB.prepare('SELECT * FROM brands WHERE id=?').bind(j.brand_id),
    c.env.DB.prepare("SELECT agent,short,full FROM events WHERE job_id=? AND kind='say' ORDER BY id DESC LIMIT 12").bind(j.id),
  ]);
  return c.json({
    ...jobOut(j), docs: Object.fromEntries((d.results as { key: string; json: string }[]).map((x) => [x.key, parse(x.json, null)])),
    files: (f.results as unknown as FileRow[]).map(fileOut), costs: k.results, brand: brandOut(b.results[0] as unknown as BrandRow), talk: r.results,
    rate: (await getSettings(c.env)).usd_inr,
  });
});

/** An answer at one of the 4 stops: ticks and comments go to the engine and into the brand's taste notes. */
app.post('/api/jobs/:id/answer', async (c) => {
  const b = await c.req.json<{ approval: Approval; decision: 'approve' | 'revise'; ticks?: Record<string, boolean>; comments?: Record<string, string>; comment?: string; labels?: Record<string, string> }>();
  const j = await getJob(c.env, c.req.param('id'));
  if (!j) return c.json({ error: 'Job not found.' }, 404);
  if (j.status !== 'waiting' || j.approval !== b.approval) return c.json({ error: 'This step was already answered.' }, 409);
  const comment = (b.comment ?? '').trim();
  const comments = Object.fromEntries(Object.entries(b.comments ?? {}).map(([k, v]) => [k, String(v).trim()]).filter(([, v]) => v));
  if (b.decision === 'revise' && !comment && !Object.keys(comments).length && !Object.values(b.ticks ?? {}).includes(false)) return c.json({ error: 'Write what to change first.' }, 400);
  const label = (id: string) => (b.labels?.[id] ?? id).slice(0, 200);
  const taste: [string, string][] = [];
  const where = APPROVAL_TITLES[b.approval];
  if (comment) taste.push(['comment', `${where}: ${comment}`]);
  for (const [k, v] of Object.entries(comments)) taste.push(['comment', `${where}, on “${label(k)}”: ${v}`]);
  for (const [k, v] of Object.entries(b.ticks ?? {})) if (!v) taste.push(['rejected', `${where}: said no to “${label(k)}”`]);
  const liked = Object.entries(b.ticks ?? {}).filter(([, v]) => v).map(([k]) => label(k));
  if (b.decision === 'approve' && b.approval === 'ideas' && liked.length) taste.push(['liked', `${where}: said yes to ${liked.join('; ')}`.slice(0, 1500)]);
  // Claim the stop first, so a double tap cannot answer it twice.
  const claim = await c.env.DB.prepare("UPDATE jobs SET status='queued', approval=NULL, attempts=0, queued_at=?, updated_at=? WHERE id=? AND status='waiting' AND approval=?").bind(now(), now(), j.id, b.approval).run();
  if (!claim.meta.changes) return c.json({ error: 'This step was already answered.' }, 409);
  await c.env.DB.batch([
    putDoc(c.env, j.id, `answer_${b.approval}`, { decision: b.decision, ticks: b.ticks ?? {}, comments, comment, at: now() }),
    ...taste.map(([kind, text]) => c.env.DB.prepare('INSERT INTO taste(brand_id,job_id,kind,text,ts) VALUES(?,?,?,?,?)').bind(j.brand_id, j.id, kind, text, now())),
  ]);
  later(c, dispatch(c.env, originOf(c)));
  return c.json({ ok: true });
});
app.post('/api/jobs/:id/fix', async (c) => {
  const b = await c.req.json<{ reel: number; text: string }>();
  const j = await getJob(c.env, c.req.param('id'));
  if (!j || j.status !== 'done') return c.json({ error: 'You can ask for fixes once the reels are finished.' }, 409);
  const text = String(b.text ?? '').trim();
  if (!text || ![1, 2, 3].includes(b.reel)) return c.json({ error: 'Write what to fix.' }, 400);
  await c.env.DB.batch([
    putDoc(c.env, j.id, 'fix_request', { reel: b.reel, text, at: now() }),
    c.env.DB.prepare('INSERT INTO taste(brand_id,job_id,kind,text,ts) VALUES(?,?,?,?,?)').bind(j.brand_id, j.id, 'comment', `Fix on reel ${b.reel}: ${text}`, now()),
  ]);
  await enqueue(c.env, j.id);
  later(c, dispatch(c.env, originOf(c)));
  return c.json({ ok: true });
});
app.post('/api/jobs/:id/results', async (c) => {
  const b = await c.req.json<{ reel: number; views: number; enquiries: number; note?: string }>();
  const j = await getJob(c.env, c.req.param('id'));
  if (!j) return c.json({ error: 'Job not found.' }, 404);
  const cur = await getDoc<Record<string, unknown>>(c.env, j.id, 'results', {});
  const plan = await getDoc<{ hooks?: { reel: number; text: string; type?: string }[] } | null>(c.env, j.id, 'plan_view', null);
  const hook = plan?.hooks?.find((h) => h.reel === b.reel);
  const views = Math.max(0, Number(b.views) || 0);
  const enq = Math.max(0, Number(b.enquiries) || 0);
  await c.env.DB.batch([
    putDoc(c.env, j.id, 'results', { ...cur, [b.reel]: { views, enquiries: enq, note: b.note ?? '', at: now() } }),
    c.env.DB.prepare('INSERT INTO taste(brand_id,job_id,kind,text,ts) VALUES(?,?,?,?,?)').bind(j.brand_id, j.id, 'result',
      `“${j.title}” reel ${b.reel}${hook ? ` (hook: ${hook.text})` : ''} got ${views} views and ${enq} enquiries. ${b.note ?? ''}`.trim(), now()),
  ]);
  return c.json({ ok: true });
});
app.post('/api/jobs/:id/retry', async (c) => {
  const j = await getJob(c.env, c.req.param('id'));
  const b = await c.req.json<{ cap_inr?: number }>().catch(() => ({} as { cap_inr?: number }));
  if (!j || !['failed', 'paused_cap', 'cancelled'].includes(j.status)) return c.json({ error: 'This job is not stopped.' }, 409);
  if (Number(b.cap_inr) > 0) await c.env.DB.prepare('UPDATE jobs SET cap_inr=? WHERE id=?').bind(Number(b.cap_inr), j.id).run();
  await c.env.DB.prepare('UPDATE jobs SET demo=? WHERE id=?').bind((await getKeys(c.env)).GEMINI_API_KEY ? 0 : 1, j.id).run();
  await enqueue(c.env, j.id);
  later(c, dispatch(c.env, originOf(c)));
  return c.json({ ok: true });
});
app.post('/api/jobs/:id/cancel', async (c) => {
  const id = c.req.param('id');
  await c.env.DB.batch([
    c.env.DB.prepare("UPDATE jobs SET status='cancelled', approval=NULL, run_id=NULL, updated_at=? WHERE id=? AND status!='done'").bind(now(), id),
    c.env.DB.prepare('DELETE FROM agent_state WHERE job_id=?').bind(id),
  ]);
  later(c, dispatch(c.env, originOf(c)));
  return c.json({ ok: true });
});
app.all('/api/*', (c) => c.json({ error: 'Not found.' }, 404));

// ---------- Engine ----------
app.use('/engine/*', async (c, next) => {
  if (!c.env.ENGINE_SECRET || !(await sameSecret(c.req.header('x-engine-secret') ?? '', c.env.ENGINE_SECRET))) return c.json({ error: 'No.' }, 401);
  await next();
});
app.route('/engine/files', files);
app.get('/engine/jobs/:id', async (c) => {
  const j = await getJob(c.env, c.req.param('id'));
  if (!j) return c.json({ error: 'missing' }, 404);
  const [d, f, b, t] = await c.env.DB.batch([
    c.env.DB.prepare('SELECT key,json FROM docs WHERE job_id=?').bind(j.id),
    c.env.DB.prepare("SELECT * FROM files WHERE (job_id=? OR (brand_id=? AND kind IN ('footage','logo','music'))) AND status='ready' ORDER BY created_at DESC LIMIT 500").bind(j.id, j.brand_id),
    c.env.DB.prepare('SELECT * FROM brands WHERE id=?').bind(j.brand_id),
    c.env.DB.prepare('SELECT kind,text FROM taste WHERE brand_id=? ORDER BY id DESC LIMIT 60').bind(j.brand_id),
  ]);
  const [settings, keys, pb] = await Promise.all([getSettings(c.env), getKeys(c.env), playbook(c.env)]);
  return c.json({
    job: { ...j, input: parse(j.input, {}) }, brand: brandOut(b.results[0] as unknown as BrandRow),
    docs: Object.fromEntries((d.results as { key: string; json: string }[]).map((x) => [x.key, parse(x.json, null)])),
    files: (f.results as unknown as FileRow[]).map(fileOut), taste: t.results, settings, keys, prices: PRICES, playbook: pb.text,
  });
});
app.post('/engine/jobs/:id/sync', async (c) => c.json(await sync(c.env, (await savedOrigin(c.env)) || originOf(c), c.req.param('id'), await c.req.json(), (p) => later(c, p))));
app.put('/engine/brands/:id', async (c) => {
  const b = await c.req.json<{ style?: object; grade?: object }>();
  await c.env.DB.prepare('UPDATE brands SET style=COALESCE(?,style), grade=COALESCE(?,grade) WHERE id=?')
    .bind(b.style ? JSON.stringify(b.style) : null, b.grade ? JSON.stringify(b.grade) : null, c.req.param('id')).run();
  return c.json({ ok: true });
});
app.put('/engine/files/:id/meta', async (c) => {
  const f = await getFile(c.env, c.req.param('id'));
  if (!f) return c.json({ error: 'missing' }, 404);
  await c.env.DB.prepare('UPDATE files SET meta=? WHERE id=?').bind(JSON.stringify({ ...parse(f.meta, {}), ...(await c.req.json<object>()) }), f.id).run();
  return c.json({ ok: true });
});

export default {
  fetch: app.fetch,
  async scheduled(ev, env, ctx) {
    if (ev.cron === '30 3 * * 1') { ctx.waitUntil(trendScout(env)); return; }
    ctx.waitUntil(rescue(env).then(async () => dispatch(env, await savedOrigin(env))));
  },
} satisfies ExportedHandler<Env>;
