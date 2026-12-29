import { useMemo, useState } from 'react';
import { api, raw, secs, useLoad } from './api.ts';
import { APPROVAL_TITLES, castOf, STAGES, type Approval } from '../shared/cast.ts';
import { Act, Clip, Field, Link, Loading, Note, Status, Time } from './ui.tsx';
import type { JobFull, PlanItem } from './types.ts';

export function JobPage({ id }: { id: string }) {
  const { data: j, error, reload } = useLoad<JobFull>(`/jobs/${id}`, 4000);
  const [cap, setCap] = useState('');
  if (!j) return <Loading error={error} />;
  const spent = j.spent_usd * j.rate;
  const stopped = ['failed', 'paused_cap', 'cancelled'].includes(j.status);
  return (
    <>
      <div className="row"><h1>{j.title}</h1><Status s={j.status} /></div>
      <p className="muted"><Link to={`/brands/${j.brand_id}`}>{j.brand.name}</Link>{j.demo && ' · Demo run without AI'}</p>
      <Steps j={j} />
      <div className="meter"><span>Rs {spent.toFixed(spent < 10 ? 1 : 0)} of Rs {Math.round(j.cap_inr)}</span><progress max={j.cap_inr} value={spent} aria-label="Cost so far" />
        <details><summary>Where it went</summary>{j.costs.length ? <ul className="plain">{j.costs.map((c, i) => <li key={i}>{STAGES.find((s) => s.id === c.step)?.label ?? (c.step === 'chat' ? 'Chat with Krishnan' : c.step)}, {c.provider}: Rs {(c.usd * j.rate).toFixed(2)}</li>)}</ul> : <p className="muted">Nothing spent yet.</p>}</details></div>
      {j.error && <Note tone="bad">{j.error}</Note>}
      {stopped && <div className="card inline">{j.status === 'paused_cap' && <Field label="New limit in rupees"><input inputMode="numeric" value={cap} placeholder={String(Math.round(j.cap_inr * 1.5))} onChange={(e) => setCap(e.target.value.replace(/\D/g, ''))} /></Field>}
        <Act kind="main" run={async () => { await api('POST', `/jobs/${id}/retry`, { cap_inr: j.status === 'paused_cap' ? Number(cap) || Math.round(j.cap_inr * 1.5) : undefined }); await reload(); }}>{j.status === 'paused_cap' ? 'Raise limit and carry on' : 'Retry from here'}</Act></div>}
      {j.status === 'waiting' && j.approval && <Approve key={j.approval + ({ audio: j.docs.view_audio, ideas: j.docs.view_ideas, plan: j.docs.plan_view, teaser: j.docs.view_teaser }[j.approval]?.round ?? 0)} j={j} reload={reload} />}
      {(j.status === 'running' || j.status === 'queued') && !(j.status === 'running' && j.stage === 'fix') && <div className="card"><h2>{j.status === 'queued' ? 'Waiting in line' : j.label}</h2><p className="muted">You can leave this page. You get a notification when the team needs you. <Link to="/">Watch the office</Link></p>
        {j.talk.length > 0 && <ul className="said">{j.talk.slice(0, 5).map((t, i) => <li key={i}><b>{castOf(t.agent)?.name}:</b> {t.full || t.short}</li>)}</ul>}</div>}
      {j.files.some((f) => f.kind === 'reel') && <Results j={j} reload={reload} />}
      <Past j={j} />
      {!['done', 'cancelled'].includes(j.status) && <Act confirm="Yes, cancel this job" run={async () => { await api('POST', `/jobs/${id}/cancel`); await reload(); }}>Cancel job</Act>}
    </>
  );
}

function Steps({ j }: { j: JobFull }) {
  const at = STAGES.findIndex((s) => s.id === j.stage);
  const all = j.status === 'done' || j.stage === 'fix';
  return <ol className="steps" aria-label="Progress">{STAGES.map((s, i) => {
    const st = all || i < at || (j.docs.state?.done ?? []).includes(s.id) ? 'done' : i === at ? 'now' : '';
    return <li key={s.id} className={`${st} ${s.approval ? 'stop' : ''}`} title={s.label} aria-current={st === 'now' ? 'step' : undefined}><span className="sr">{s.label}{st === 'done' ? ', done' : ''}</span></li>;
  })}</ol>;
}

type Reply = { ticks?: Record<string, boolean>; comments?: Record<string, string>; labels?: Record<string, string> };
function Approve({ j, reload }: { j: JobFull; reload: () => Promise<void> }) {
  const a = j.approval!;
  const d = j.docs;
  const start = useMemo(() => {
    const t: Record<string, boolean> = {};
    d.view_ideas && a === 'ideas' && d.view_ideas.ideas.forEach((i) => { t[i.id] = i.pick; });
    a === 'audio' && d.view_audio?.cuts.forEach((c) => { t[c.id] = true; });
    if (a === 'plan') { d.plan_view?.items.forEach((i) => { t[i.id] = true; }); d.plan_view?.shots.forEach((s) => { t[s.id] = true; }); }
    return t;
  }, []);
  const [ticks, setTicks] = useState(start);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [comment, setComment] = useState('');
  const labels: Record<string, string> = {};
  d.view_ideas?.ideas.forEach((i) => { if (a === 'ideas') labels[i.id] = i.title; });
  d.view_audio?.cuts.forEach((c) => { if (a === 'audio') labels[c.id] = `cut “${c.text}”`; });
  if (a === 'plan') { d.plan_view?.items.forEach((i) => { labels[i.id] = `${i.kind}: ${i.title}`; }); d.plan_view?.shots.forEach((s) => { labels[s.id] = `shot at ${secs(s.s)}: ${s.what}`; }); }
  const send = (decision: 'approve' | 'revise') => async () => { await api('POST', `/jobs/${j.id}/answer`, { approval: a, decision, ticks, comments, comment, labels } satisfies Reply & Record<string, unknown>); await reload(); scrollTo(0, 0); };
  const wrote = Boolean(comment.trim() || Object.values(comments).some((c) => c.trim()));
  const changed = Object.keys(start).some((k) => start[k] !== ticks[k]);
  const tick = (id: string) => ({ checked: ticks[id] ?? true, onChange: () => setTicks({ ...ticks, [id]: !(ticks[id] ?? true) }) });
  const say = (id: string) => ({ value: comments[id] ?? '', onChange: (e: { target: { value: string } }) => setComments({ ...comments, [id]: e.target.value }) });
  const round = { audio: d.view_audio, ideas: d.view_ideas, plan: d.plan_view, teaser: d.view_teaser }[a]?.round ?? 1;
  return (
    <section className="approve">
      <h2>{APPROVAL_TITLES[a]}{round > 1 ? `, version ${round}` : ''}</h2>
      {a === 'audio' && d.view_audio && <Audio v={d.view_audio} tick={tick} />}
      {a === 'ideas' && d.view_ideas && <><p className="lead">Tick the ideas to keep. Shakuni has already ticked the ones that work well together.</p><ul className="ideas">{d.view_ideas.ideas.map((i) => (
        <li key={i.id} className={i.ok ? '' : 'no'}><label className="tick"><input type="checkbox" disabled={!i.ok} {...tick(i.id)} checked={i.ok && ticks[i.id]} /><span><b>{i.title}</b><span>{i.detail}</span><span className="muted">{i.ok ? '' : 'Not possible. '}{i.by ? castOf(i.by)?.name + ': ' : ''}{i.why}</span></span></label></li>))}</ul></>}
      {a === 'plan' && d.plan_view && <Plan v={d.plan_view} tick={tick} say={say} />}
      {a === 'teaser' && d.view_teaser && <div className="split"><Clip id={d.view_teaser.file} label="Teaser" /><div><p className="lead">Short pieces of the first reel, with the voice, music and every kind of effect. Say yes and the 3 full reels are made.</p>{d.view_teaser.note && <Note tone="bad">{d.view_teaser.note}</Note>}<p className="muted">Pieces from: {d.view_teaser.parts.map((p) => `${secs(p[0])}–${secs(p[1])}`).join(', ')}. The jumps between pieces are only in the teaser.</p></div></div>}
      <div className="reply">
        <Field label={a === 'audio' ? 'Anything to change in the sound?' : 'Tell Krishnan what to change'}><textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder={a === 'audio' ? 'For example: music a little lower' : 'For example: make the opening faster'} /></Field>
        <div className="btns">
          <Act kind="main" disabled={wrote} run={send('approve')}>{a === 'teaser' ? 'Yes, make the 3 reels' : changed && a !== 'ideas' ? 'Approve with these ticks' : 'Approve'}</Act>
          <Act disabled={!wrote && !(changed && a !== 'teaser')} run={send('revise')}>Send changes and show me again</Act>
        </div>
        {wrote && <p className="muted">You wrote a change, so it goes back to the team first. Clear the text to approve.</p>}
      </div>
    </section>
  );
}

type Tick = (id: string) => { checked: boolean; onChange: () => void };
type Say = (id: string) => { value: string; onChange: (e: { target: { value: string } }) => void };
function Audio({ v, tick }: { v: NonNullable<JobFull['docs']['view_audio']>; tick: Tick }) {
  return (
    <>
      <audio className="big" controls src={raw(v.file)} aria-label="Cleaned voice with music" />
      {v.warn && <Note tone="bad">{v.warn}</Note>}
      <p className="lead">{v.note} The voiceover went from {Math.round(v.was)} to {v.duration.toFixed(1)} seconds{v.song ? `, over “${v.song}”` : ', with no song'}.</p>
      {v.cuts.length > 0 && <><h3>What was cut</h3><p className="muted">Untick a line to put it back.</p><ul className="rows">{v.cuts.map((c) => <li key={c.id}><label className="tick"><input type="checkbox" {...tick(c.id)} /><span>“{c.text}” <span className="muted">{c.why}</span></span></label></li>)}</ul></>}
      <details><summary>Read the captions</summary><ul className="plain">{v.lines.map((l, i) => <li key={i}><Time s={l.s} /> {l.text}{l.text !== l.said && <span className="muted"> (spoken: {l.said})</span>}</li>)}</ul></details>
    </>
  );
}

function Plan({ v, tick, say }: { v: NonNullable<JobFull['docs']['plan_view']>; tick: Tick; say: Say }) {
  return (
    <>
      <p className="lead">{v.summary}</p>
      {v.note && <Note tone="bad">{v.note}</Note>}
      <p className="muted">Untick what you do not want, or write a comment on it. Previews are small and rough; the final is full quality.</p>
      <div className="plan">{v.items.map((i) => <Item key={i.id} i={i} tick={tick} say={say} />)}</div>
      <h3>Every shot, in order</h3>
      <p className="muted">Untick a shot to swap it for another one.</p>
      <div className="shots">{v.shots.map((s, n) => (
        <label key={s.id} className={`shot ${tick(s.id).checked ? '' : 'off'}`}>
          <span className="thumb" style={{ backgroundImage: `url(${raw(v.sheet)})`, backgroundSize: `${10 * 100}% auto`, backgroundPosition: `${((n % 10) / 9) * 100}% ${v.shots.length > 10 ? (Math.floor(n / 10) / (Math.ceil(v.shots.length / 10) - 1)) * 100 : 0}%` }}><input type="checkbox" {...tick(s.id)} aria-label={`Keep the shot at ${secs(s.s)}`} /></span>
          <span className="cap"><Time s={s.s} e={s.e} /><b>{s.said || 'Music'}</b><span className="muted">{s.what}{s.from ? ` (${s.from})` : ''}. {s.effect}{s.speed < 0.99 ? ', slowed down' : ''}.</span></span>
        </label>))}</div>
      <button type="button" className="btn small start" onClick={() => { const b = URL.createObjectURL(new Blob([JSON.stringify(v, null, 2)], { type: 'application/json' })); const a = document.createElement('a'); a.href = b; a.download = 'timeline.json'; a.click(); URL.revokeObjectURL(b); }}>Download the timeline file</button>
    </>
  );
}
function Item({ i, tick, say }: { i: PlanItem; tick: Tick; say: Say }) {
  const t = tick(i.id);
  const [open, setOpen] = useState(false);
  return (
    <article className={`item ${t.checked ? '' : 'off'}`}>
      {i.preview && <video src={raw(i.preview) + '#t=0.8'} controls playsInline preload="metadata" loop aria-label={`Preview: ${i.title}`} />}
      <div className="body">
        <label className="tick"><input type="checkbox" {...t} /><span><b>{i.title}</b><span className="muted">{i.kind}{i.e > i.s ? <>, <Time s={i.s} /></> : ''}{i.user ? ', your request' : ''}</span></span></label>
        {i.said && <p className="quote">“{i.said}”</p>}
        <p>{i.reason}</p>
        {open || say(i.id).value ? <textarea rows={2} autoFocus aria-label={`Comment on ${i.title}`} placeholder="What should change here?" {...say(i.id)} /> : <button type="button" className="btn small" onClick={() => setOpen(true)}>Comment</button>}
      </div>
    </article>
  );
}

const NUM = ['', 'one', 'two', 'three'];
function Results({ j, reload }: { j: JobFull; reload: () => Promise<void> }) {
  const [phone, setPhone] = useState(false);
  const pick = (kind: string, r: number) => j.files.filter((f) => f.kind === kind && f.meta.reel === r).at(-1);
  const x = j.docs.extras;
  return (
    <section>
      <div className="row"><h2>Your reels</h2><label className="tick"><input type="checkbox" checked={phone} onChange={() => setPhone(!phone)} /><span>Show as on Instagram</span></label></div>
      {x?.fix_note && <Note>{x.fix_note}</Note>}
      {x?.ai_images && <Note>This job uses images made by AI. If they look realistic, turn on Instagram’s AI label when you post.</Note>}
      <div className="reels">{[1, 2, 3].map((r) => {
        const v = pick('reel', r);
        if (!v) return null;
        const beat = pick('reel_beat', r), cover = pick('cover', r), c = j.docs.checks?.[r], p = x?.posts?.[r - 1];
        const bad = c?.tech.filter((t) => !t.ok) ?? [];
        return (
          <article key={r} className="card reel">
            <h3>Reel {NUM[r]}</h3>
            <div className={`frame ${phone ? 'ig' : ''}`}><Clip id={v.id} label={`Reel ${r}`} poster={cover ? raw(cover.id) : undefined} />{phone && <Insta name={j.brand.name} text={p?.caption ?? ''} />}</div>
            <div className="btns"><a className="btn main" href={raw(v.id) + '?dl=' + v.name}>Download</a>{beat && <a className="btn" href={raw(beat.id) + '?dl=' + beat.name}>Beat-only version</a>}{cover && <a className="btn" href={raw(cover.id) + '?dl=' + cover.name}>Cover</a>}</div>
            {c && <details><summary>{c.ad ? `Ad score ${c.ad.score} of 100. ` : ''}{bad.length ? `${bad.length} checks need a look` : 'All technical checks passed'}</summary>
              {c.ad && <><p>{c.ad.verdict}</p>{c.ad.problems.length > 0 && <ul className="plain">{c.ad.problems.map((q, i) => <li key={i}><Time s={q.at} /> {q.what}</li>)}</ul>}</>}
              <ul className="plain">{c.tech.map((t) => <li key={t.name} className={t.ok ? '' : 'bad'}>{t.ok ? '✓' : '!'} {t.name}: {t.detail}</li>)}</ul></details>}
            {p && <Post text={`${p.caption}\n\n${p.hashtags.join(' ')}`} />}
            {j.status === 'done' && <><Fix id={j.id} reel={r} reload={reload} /><Numbers id={j.id} reel={r} now={j.docs.results?.[r]} reload={reload} /></>}
          </article>
        );
      })}</div>
      {x?.credits?.length ? <p className="muted">Image credits: {x.credits.map((c, i) => <span key={i}>{i ? ', ' : ''}<a href={/^https:/.test(c.url) ? c.url : '#'} target="_blank" rel="noreferrer">{c.text}</a></span>)}</p> : null}
    </section>
  );
}
const Insta = ({ name, text }: { name: string; text: string }) => (
  <div className="insta" aria-hidden="true"><b className="r">Reels</b><div className="side">{['M12 20s-7-4.400-7-10a4 4 0 0 1 7-2.500A4 4 0 0 1 19 10c0 5.600-7 10-7 10z', 'M12 4a8 8 0 0 0-6.800 12.200L4 20l3.900-1.100A8 8 0 1 0 12 4z', 'M21 3 3 10.500l7 2.500 2.500 7z'].map((d) => <svg key={d} viewBox="0 0 24 24"><path d={d} fill="none" stroke="#fff" strokeWidth={1.800} strokeLinejoin="round" /></svg>)}</div><div className="low"><b>{name.toLowerCase().replace(/\s+/g, '_')}</b><span>{text.split('\n')[0]}</span></div></div>
);
function Post({ text }: { text: string }) {
  const [t, setT] = useState(text);
  const [ok, setOk] = useState(false);
  return <details><summary>Caption and hashtags</summary><textarea rows={7} value={t} onChange={(e) => { setT(e.target.value); setOk(false); }} aria-label="Instagram caption" /><button type="button" className="btn small" onClick={async () => { await navigator.clipboard.writeText(t); setOk(true); }}>{ok ? 'Copied' : 'Copy'}</button></details>;
}
function Fix({ id, reel, reload }: { id: string; reel: number; reload: () => Promise<void> }) {
  const [t, setT] = useState('');
  return <details><summary>Ask for a fix</summary><textarea rows={3} value={t} onChange={(e) => setT(e.target.value)} aria-label="What to fix" placeholder="At 0:08 use a different shot" /><Act disabled={!t.trim()} run={async () => { await api('POST', `/jobs/${id}/fix`, { reel, text: t }); setT(''); await reload(); }}>Send to Krishnan</Act></details>;
}
function Numbers({ id, reel, now, reload }: { id: string; reel: number; now?: { views: number; enquiries: number; note: string }; reload: () => Promise<void> }) {
  const [v, setV] = useState({ views: String(now?.views ?? ''), enquiries: String(now?.enquiries ?? ''), note: now?.note ?? '' });
  const set = (k: 'views' | 'enquiries' | 'note') => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  return <details><summary>{now ? `${now.views} views, ${now.enquiries} enquiries` : 'Add views and enquiries later'}</summary><Field label="Views"><input inputMode="numeric" value={v.views} onChange={set('views')} /></Field><Field label="Enquiries"><input inputMode="numeric" value={v.enquiries} onChange={set('enquiries')} /></Field><Field label="Note"><input value={v.note} onChange={set('note')} /></Field><Act run={async () => { await api('POST', `/jobs/${id}/results`, { reel, views: Number(v.views), enquiries: Number(v.enquiries), note: v.note }); await reload(); }}>Save, so the team learns</Act></details>;
}

/** Earlier answers stay readable after the job moves on. */
function Past({ j }: { j: JobFull }) {
  const d = j.docs;
  const show = (a: Approval) => !(j.status === 'waiting' && j.approval === a);
  const reels = j.files.some((f) => f.kind === 'reel');
  return (
    <div className="past">
      {d.view_teaser && show('teaser') && !reels && <details><summary>Teaser</summary><Clip id={d.view_teaser.file} label="Teaser" /></details>}
      {d.view_audio && show('audio') && <details><summary>Voice and music</summary><audio className="big" controls preload="none" src={raw(d.view_audio.file)} /><ul className="plain">{d.view_audio.lines.map((l, i) => <li key={i}><Time s={l.s} /> {l.text}</li>)}</ul></details>}
      {d.view_ideas && show('ideas') && <details><summary>Ideas</summary><ul className="plain">{d.view_ideas.ideas.filter((i) => i.pick).map((i) => <li key={i.id}><b>{i.title}.</b> {i.detail}</li>)}</ul></details>}
      {d.plan_view && show('plan') && <details><summary>Visual plan</summary><ul className="plain">{d.plan_view.items.map((i) => <li key={i.id}><Time s={i.s} /> <b>{i.title}.</b> {i.reason}</li>)}</ul></details>}
      {d.brief?.message && <details><summary>Team brief</summary><p>{d.brief.message} {d.brief.offer}</p></details>}
    </div>
  );
}
