import { Hono } from 'hono';
import { now, parse, uid, type Env } from './env.ts';

export interface FileRow {
  id: string; brand_id: string | null; job_id: string | null; kind: string; name: string; mime: string; size: number;
  r2_key: string; status: string; upload_id: string | null; parts: string; meta: string; created_at: number;
}
/** 8 MB parts: small enough to retry on a weak connection. All parts but the last must be this size. */
export const PART = 8 * 1024 * 1024;
const MAX = 20 * 1024 ** 3;

export const fileOut = (f: FileRow) => ({
  id: f.id, brand_id: f.brand_id, job_id: f.job_id, kind: f.kind, name: f.name, mime: f.mime, size: f.size,
  status: f.status, meta: parse(f.meta, {} as Record<string, unknown>), created_at: f.created_at,
});
export const getFile = (env: Env, id: string) => env.DB.prepare('SELECT * FROM files WHERE id=?').bind(id).first<FileRow>();

/** The same file routes serve the web app (cookie) and the engine (shared secret). */
export const files = new Hono<{ Bindings: Env }>()
  .post('/', async (c) => {
    const b = await c.req.json<{ name: string; mime?: string; size: number; kind: string; brand_id?: string; job_id?: string; meta?: object }>();
    const size = Number(b.size);
    if (!b.name || !b.kind || !(size > 0)) return c.json({ error: 'This file is empty.' }, 400);
    if (size > MAX) return c.json({ error: 'This file is over 20 GB.' }, 400);
    const id = uid('f');
    const mime = b.mime || 'application/octet-stream';
    // "raw/" files move to cheaper storage after 30 days; everything else stays.
    const raw = ['footage', 'sample', 'voice'].includes(b.kind);
    const key = `${raw ? 'raw' : 'keep'}/${b.brand_id ?? 'none'}/${id}`;
    const up = await c.env.BUCKET.createMultipartUpload(key, { httpMetadata: { contentType: mime } });
    await c.env.DB.prepare('INSERT INTO files(id,brand_id,job_id,kind,name,mime,size,r2_key,status,upload_id,meta,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .bind(id, b.brand_id ?? null, b.job_id ?? null, b.kind, b.name.slice(0, 200), mime, size, key, 'uploading', up.uploadId, JSON.stringify(b.meta ?? {}), now()).run();
    return c.json({ id, part_size: PART });
  })
  .get('/:id', async (c) => {
    const f = await getFile(c.env, c.req.param('id'));
    if (!f) return c.json({ error: 'File not found.' }, 404);
    return c.json({ ...fileOut(f), part_size: PART, parts: parse<{ partNumber: number }[]>(f.parts, []).map((p) => p.partNumber) });
  })
  .put('/:id/parts/:n', async (c) => {
    const f = await getFile(c.env, c.req.param('id'));
    const n = Number(c.req.param('n'));
    if (!f || f.status !== 'uploading' || !f.upload_id) return c.json({ error: 'This upload is closed.' }, 409);
    if (!(n >= 1 && n <= 10000) || !c.req.raw.body) return c.json({ error: 'Bad part.' }, 400);
    const p = await c.env.BUCKET.resumeMultipartUpload(f.r2_key, f.upload_id).uploadPart(n, c.req.raw.body);
    await c.env.DB.prepare("UPDATE files SET parts=json_insert(parts,'$[#]',json(?)) WHERE id=?")
      .bind(JSON.stringify({ partNumber: p.partNumber, etag: p.etag }), f.id).run();
    return c.json({ ok: true });
  })
  .post('/:id/complete', async (c) => {
    const f = await getFile(c.env, c.req.param('id'));
    if (!f) return c.json({ error: 'File not found.' }, 404);
    if (f.status === 'ready') return c.json(fileOut(f));
    const last = new Map(parse<R2UploadedPart[]>(f.parts, []).map((p) => [p.partNumber, p]));
    const want = Math.ceil(f.size / PART);
    if (last.size !== want) return c.json({ error: `Upload is not finished: ${last.size} of ${want} parts.` }, 409);
    const parts = [...last.values()].sort((a, b) => a.partNumber - b.partNumber);
    const obj = await c.env.BUCKET.resumeMultipartUpload(f.r2_key, f.upload_id!).complete(parts);
    await c.env.DB.prepare("UPDATE files SET status='ready', size=?, upload_id=NULL, parts='[]' WHERE id=?").bind(obj.size, f.id).run();
    return c.json(fileOut({ ...f, status: 'ready', size: obj.size }));
  })
  .get('/:id/raw', async (c) => {
    const f = await getFile(c.env, c.req.param('id'));
    if (!f || f.status !== 'ready') return c.json({ error: 'File not found.' }, 404);
    const h = new Headers({ 'content-type': f.mime, 'accept-ranges': 'bytes', 'cache-control': 'private, max-age=86400', 'x-content-type-options': 'nosniff', 'content-security-policy': "sandbox; default-src 'none'; style-src 'unsafe-inline'" });
    if (c.req.query('dl') !== undefined) h.set('content-disposition', `attachment; filename*=UTF-8''${encodeURIComponent(c.req.query('dl') || f.name)}`);
    const m = /^bytes=(\d*)-(\d*)$/.exec(c.req.header('range') ?? '');
    if (m && (m[1] || m[2])) {
      const start = m[1] ? Number(m[1]) : Math.max(0, f.size - Number(m[2]));
      const end = m[1] && m[2] ? Math.min(Number(m[2]), f.size - 1) : f.size - 1;
      if (start > end) return new Response(null, { status: 416, headers: { 'content-range': `bytes */${f.size}` } });
      const o = await c.env.BUCKET.get(f.r2_key, { range: { offset: start, length: end - start + 1 } });
      if (!o) return c.json({ error: 'File not found.' }, 404);
      h.set('content-range', `bytes ${start}-${end}/${f.size}`);
      h.set('content-length', String(end - start + 1));
      return new Response(o.body, { status: 206, headers: h });
    }
    const o = await c.env.BUCKET.get(f.r2_key);
    if (!o) return c.json({ error: 'File not found.' }, 404);
    h.set('content-length', String(o.size));
    return new Response(o.body, { headers: h });
  })
  .delete('/:id', async (c) => {
    const f = await getFile(c.env, c.req.param('id'));
    if (!f) return c.json({ ok: true });
    if (f.status === 'uploading' && f.upload_id) await c.env.BUCKET.resumeMultipartUpload(f.r2_key, f.upload_id).abort().catch(() => {});
    else await c.env.BUCKET.delete(f.r2_key);
    await c.env.DB.prepare('DELETE FROM files WHERE id=?').bind(f.id).run();
    return c.json({ ok: true });
  });
