import { useCallback, useEffect, useRef, useState } from 'react';
import { api, go, useLoad, usePath } from './api.ts';
import { castOf, CAST, type AgentId } from '../shared/cast.ts';
import { Office, type OfficeData } from './Office.tsx';
import { Act, Field, Link, Note, Status } from './ui.tsx';
import type { JobRow, Me } from './types.ts';
import { Brands, BrandPage } from './Brands.tsx';
import { Jobs, NewJob } from './Jobs.tsx';
import { JobPage } from './JobPage.tsx';
import { Settings } from './Settings.tsx';

export function App() {
  const path = usePath();
  const watch = /^\/watch\/(\w+)/.exec(path);
  if (watch) return <Watch token={watch[1]} />;
  return <Private path={path} />;
}

function Private({ path }: { path: string }) {
  const [me, setMe] = useState<Me | null | false>(null);
  const load = useCallback(() => { api<Me>('GET', '/me').then(setMe, (e) => setMe(e.status === 401 ? false : null)); }, []);
  useEffect(() => { load(); const f = () => setMe(false); addEventListener('signed-out', f); return () => removeEventListener('signed-out', f); }, [load]);
  if (me === null) return <p className="muted pad">Loading…</p>;
  if (me === false) return <Login done={load} />;
  const [, a, b] = path.split('/');
  const nav: [string, string, string][] = [['/', 'Office', ''], ['/jobs', 'Jobs', 'jobs'], ['/brands', 'Brands', 'brands'], ['/settings', 'Settings', 'settings']];
  return (
    <>
      <header className="top">
        <Link to="/" className="logo"><img src="/icon.svg" alt="" width={34} height={34} /><span>Reel Sabha</span></Link>
        <nav aria-label="Main">{nav.map(([to, l, k]) => <Link key={to} to={to} className={(a ?? '') === k ? 'on' : ''} aria-current={(a ?? '') === k ? 'page' : undefined}>{l}</Link>)}</nav>
        <Link to="/new" className="btn main">New job</Link>
      </header>
      {!me.keys.GEMINI_API_KEY && a !== 'settings' && <div className="strip"><span><b>Demo mode.</b> Real editing works, but the team cannot see your footage or think until you add the Gemini key.</span> <Link to="/settings">Add key</Link></div>}
      <main className={a === undefined || a === '' ? 'wide' : ''}>
        {!a ? <Home /> : a === 'jobs' && b ? <JobPage key={b} id={b} /> : a === 'jobs' ? <Jobs /> : a === 'new' ? <NewJob me={me} /> : a === 'brands' && b ? <BrandPage key={b} id={b} /> : a === 'brands' ? <Brands /> : a === 'settings' ? <Settings me={me} reload={load} /> : <Note>This page does not exist. <Link to="/">Go to the office</Link></Note>}
      </main>
    </>
  );
}

function Login({ done }: { done: () => void }) {
  const [p, setP] = useState('');
  const [err, setErr] = useState('');
  return (
    <form className="login" onSubmit={async (e) => { e.preventDefault(); setErr(''); try { await api('POST', '/login', { password: p }); done(); } catch (x) { setErr((x as Error).message); } }}>
      <img src="/icon.svg" alt="" width={72} height={72} /><h1>Reel Sabha</h1>
      <input type="text" name="username" autoComplete="username" value="owner" readOnly hidden />
      <Field label="Password"><input type="password" autoComplete="current-password" autoFocus value={p} onChange={(e) => setP(e.target.value)} /></Field>
      {err && <Note tone="bad">{err}</Note>}
      <button className="btn main" disabled={!p}>Enter the sabha</button>
    </form>
  );
}

/** Poll for new office events. Two seconds is quick enough to feel live and cheap enough to leave open. */
function useOffice(url: string) {
  const [data, setData] = useState<OfficeData | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let stop = false;
    let last = 0;
    let ref = '';
    let t: ReturnType<typeof setTimeout>;
    const tick = async () => {
      if (!document.hidden) {
        try {
          let d = await api<OfficeData>('GET', `${url}${url.includes('?') ? '&' : '?'}after=${last}`);
          if ((d.job?.ref ?? '') !== ref && last) d = await api<OfficeData>('GET', url);
          ref = d.job?.ref ?? '';
          last = d.last;
          if (!stop) { setData(d); setError(''); }
        } catch (e) { if (!stop) setError((e as Error).message); }
      }
      if (!stop) t = setTimeout(tick, 2000);
    };
    void tick();
    return () => { stop = true; clearTimeout(t); };
  }, [url]);
  return { data, error };
}

function Home() {
  const { data, error } = useOffice('/office');
  const jobs = useLoad<JobRow[]>('/jobs', 8000);
  const [pick, setPick] = useState<AgentId | null>(null);
  const [speak, setSpeak] = useState('');
  useEffect(() => { if (!speak) return; const t = setTimeout(() => setSpeak(''), 4000 + speak.length * 45); return () => clearTimeout(t); }, [speak]);
  const open = (jobs.data ?? []).filter((j) => !['done', 'cancelled'].includes(j.status));
  const j = data?.job;
  return (
    <div className="home">
      <section className="floor" aria-label="The office">
        {error && <Note tone="bad">{error}</Note>}
        <Office data={data} owner speak={speak.length > 150 ? speak.slice(0, 147) + '…' : speak} onPick={(id) => setPick(id === pick ? null : id)} picked={pick} />
        {j?.status === 'waiting' && <div className="ask"><span>Krishnan needs your yes for <b>{j.title}</b></span><Link to={`/jobs/${j.ref}`} className="btn main">Open</Link></div>}
        {pick && <AgentCard id={pick} job={j?.ref} close={() => setPick(null)} />}
        <div className="under">
          <div><h2>Open jobs</h2>{open.length ? <ul className="rows">{open.map((x) => <li key={x.id}><Link to={`/jobs/${x.id}`}><b>{x.title}</b><span className="muted">{x.brand}. {x.label}</span></Link><Status s={x.status} /></li>)}</ul> : <p className="muted">Nothing is running. <Link to="/new">Start a job</Link> and the team wakes up.</p>}</div>
          <Share />
        </div>
      </section>
      <Chat onAnswer={setSpeak} />
    </div>
  );
}

function AgentCard({ id, job, close }: { id: AgentId; job?: string; close: () => void }) {
  const c = castOf(id)!;
  const { data } = useLoad<OfficeData>(job ? `/office?job=${job}` : null, 5000);
  const said = (data?.events ?? []).filter((e) => (e.kind === 'say' || e.kind === 'log') && e.agent === id).reverse();
  return (
    <div className="card agent">
      <div className="row"><h2>{c.name} <small lang="ta">{c.tamil}</small></h2><button type="button" className="btn small" onClick={close}>Close</button></div>
      <p><b>{c.role}.</b> {c.job}</p>
      {said.length ? <ul className="said">{said.map((e) => <li key={e.id}>{e.to && e.to !== 'room' && <span className="muted">to {castOf(e.to)?.name}: </span>}{e.full || e.short}</li>)}</ul> : <p className="muted">Nothing said yet on this job.</p>}
    </div>
  );
}

interface Msg { id: number; role: string; text: string; ts: number }
export function Chat({ onAnswer, job }: { onAnswer?: (s: string) => void; job?: string }) {
  const { data, error } = useLoad<Msg[]>('/brain');
  const [more, setMore] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const all = [...(data ?? []), ...more];
  useEffect(() => { const el = end.current; if (el) el.scrollTop = el.scrollHeight; }, [all.length, busy]);
  const send = async (t: string) => {
    if (!t.trim() || busy) return;
    setBusy(true); setText('');
    const add = (role: string, x: string) => setMore((m) => [...m, { id: -Date.now() - Math.random(), role, text: x, ts: Date.now() }]);
    add('you', t);
    try {
      const r = await api<{ answer: string; noted: string }>('POST', '/brain', { text: t, job_id: job });
      add('brain', r.answer);
      if (r.noted) add('noted', `Noted for the next plan: ${r.noted}`);
      onAnswer?.(r.answer);
    } catch (e) { add('noted', (e as Error).message); setText(t); }
    setBusy(false);
  };
  return (
    <aside className="chat" aria-label="Talk to Krishnan">
      <div className="chat-head"><h2>Krishnan <small lang="ta">கிருஷ்ணன்</small></h2><span className="muted">CEO. Ask him anything about your reels.</span></div>
      <div className="msgs" ref={end} aria-live="polite">
        {error && <Note tone="bad">{error}</Note>}
        {!all.length && data && <p className="muted">Try “What is the status?” or “Make the captions bigger”. You can write in Tamil, Hindi or English.</p>}
        {all.map((m) => <div key={m.id} className={`msg ${m.role}`}>{m.text}</div>)}
        {busy && <div className="msg brain thinking">Krishnan is thinking…</div>}
      </div>
      <div className="quick">{['What is the status?', 'Who is working now?', 'What do you need from me?'].map((q) => <button key={q} type="button" className="btn small" disabled={busy} onClick={() => send(q)}>{q}</button>)}</div>
      <form onSubmit={(e) => { e.preventDefault(); void send(text); }}><input aria-label="Message to Krishnan" placeholder="Message Krishnan" value={text} onChange={(e) => setText(e.target.value)} /><button className="btn main" disabled={!text.trim() || busy}>Send</button></form>
    </aside>
  );
}

function Share() {
  const { data, reload } = useLoad<{ token: string; label: string; created_at: number }[]>('/shares');
  const [copied, setCopied] = useState('');
  const url = (t: string) => `${location.origin}/watch/${t}`;
  return (
    <div>
      <h2>Let someone watch</h2>
      <p className="muted">They see only the office moving. No files, names, costs or chat.</p>
      <ul className="rows">{(data ?? []).map((s) => (
        <li key={s.token}><span><b>{s.label}</b><code>{url(s.token)}</code></span><span className="btns">
          <button type="button" className="btn small" onClick={async () => { try { await navigator.clipboard.writeText(url(s.token)); setCopied(s.token); } catch { prompt('Copy this link', url(s.token)); } }}>{copied === s.token ? 'Copied' : 'Copy'}</button>
          <Act kind="small" confirm="Yes, turn off" run={async () => { await api('DELETE', '/shares/' + s.token); await reload(); }}>Turn off</Act></span></li>
      ))}</ul>
      <Act run={async () => { await api('POST', '/shares', { label: `Watch link ${(data?.length ?? 0) + 1}` }); await reload(); }}>Make a watch link</Act>
    </div>
  );
}

function Watch({ token }: { token: string }) {
  const { data, error } = useOffice(`/share/${token}/office`);
  const [pick, setPick] = useState<AgentId | null>(null);
  const c = castOf(pick);
  return (
    <>
      <header className="top"><span className="logo"><img src="/icon.svg" alt="" width={34} height={34} /><span>Reel Sabha</span></span><span className="muted light">Live office, watch only</span></header>
      <main className="wide">
        {error && <Note tone="bad">{error}</Note>}
        {(!error || data) && <Office data={data} owner={false} onPick={(id) => setPick(id === pick ? null : id)} picked={pick} />}
        {c && <div className="card agent"><h2>{c.name} <small lang="ta">{c.tamil}</small></h2><p><b>{c.role}.</b> {c.job}</p></div>}
        <details className="cast"><summary>Meet the team</summary><ul>{CAST.map((x) => <li key={x.id}><b>{x.name}</b> <span lang="ta">{x.tamil}</span><br /><span className="muted">{x.role}. {x.job}</span></li>)}</ul></details>
      </main>
    </>
  );
}
export { go };
