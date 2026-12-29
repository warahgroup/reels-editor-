import { useEffect, useState } from 'react';
import { api, day, go, useLoad } from './api.ts';
import { Act, Field, Link, Loading, Note, Status } from './ui.tsx';
import { Drop, useUploads } from './Drop.tsx';
import type { Brand, BrandFull, JobRow, Me } from './types.ts';

export function Jobs() {
  const { data, error } = useLoad<JobRow[]>('/jobs', 6000);
  const me = useLoad<Me>('/me');
  if (!data) return <Loading error={error} />;
  const rate = me.data?.settings.usd_inr ?? 96;
  return (
    <>
      <h1>Jobs</h1>
      <p className="lead">Jobs run one after another. A job that waits for your yes does not block the next one.</p>
      {data.length ? <div className="card"><ul className="rows">{data.map((j) => <li key={j.id}><Link to={`/jobs/${j.id}`}><b>{j.title}</b><span className="muted">{j.brand}, {day(j.created_at)}. {['done', 'cancelled'].includes(j.status) ? '' : j.label + '. '}Rs {Math.round(j.spent_usd * rate)}</span></Link><Status s={j.status} /></li>)}</ul></div>
        : <Note>No jobs yet. <Link to="/new">Start the first one</Link></Note>}
    </>
  );
}

const VIDEO = 'video/*,image/jpeg,image/png,image/webp,.mov,.mp4,.mkv,.heic';
const AUDIO = 'audio/*,video/mp4,.m4a,.mp3,.wav,.aac,.ogg,.opus';
export function NewJob({ me }: { me: Me }) {
  const { data: brands, error } = useLoad<Brand[]>('/brands');
  const [brand, setBrand] = useState('');
  const [fresh, setFresh] = useState('');
  useEffect(() => { if (brands?.length === 1 && !brand) setBrand(brands[0].id); }, [brands]);
  if (!brands) return <Loading error={error} />;
  return (
    <>
      <h1>New job</h1>
      <div className="card inline">
        {brands.length > 0 && <Field label="Brand"><select value={brand} onChange={(e) => setBrand(e.target.value)}><option value="">Pick a brand</option>{brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>}
        <Field label={brands.length ? 'Or a new brand' : 'First, name the brand'}><input value={fresh} placeholder="Brand name" onChange={(e) => setFresh(e.target.value)} /></Field>
        <Act disabled={!fresh.trim()} run={async () => { const r = await api<{ id: string }>('POST', '/brands', { name: fresh, kit: { text_lang: 'tamil' } }); go('/brands/' + r.id); }}>Create and fill its kit</Act>
      </div>
      {brand && <Form key={brand} brand={brand} me={me} />}
    </>
  );
}

function Form({ brand, me }: { brand: string; me: Me }) {
  const { data: b } = useLoad<BrandFull>(`/brands/${brand}`);
  const ups = useUploads(brand);
  const [title, setTitle] = useState('');
  const [prompt, setPrompt] = useState('');
  const [fest, setFest] = useState({ on: false, name: '', elements: '' });
  const [shelf, setShelf] = useState<string[]>([]);
  const [old, setOld] = useState<string[]>([]);
  const [mode, setMode] = useState(me.settings.mode as string);
  const [captions, setCaptions] = useState(true);
  const [cap, setCap] = useState(String(me.settings.cap_inr));
  const ids = (k: string) => ups.list.filter((u) => u.kind === k && u.status === 'ready').map((u) => u.id!);
  const moving = ups.list.some((u) => u.status !== 'ready');
  const hasFootage = ids('footage').length + old.length > 0;
  const ready = !moving && hasFootage && ids('voice').length > 0;
  const kitGap = b && !b.kit.phone && !b.kit.whatsapp;
  const toggle = (l: string[], set: (x: string[]) => void, id: string) => set(l.includes(id) ? l.filter((x) => x !== id) : [...l, id]);
  const music = b?.files.filter((f) => f.kind === 'music') ?? [];
  const clips = b?.files.filter((f) => f.kind === 'footage' && !ups.list.some((u) => u.id === f.id)) ?? [];
  return (
    <>
      {kitGap && <Note>This brand has no phone or WhatsApp yet, so the end card cannot show one. <Link to={`/brands/${brand}`}>Fill the brand kit</Link></Note>}
      <div className="two">
        <div className="card">
          <h2>Files</h2>
          <Drop ups={ups} kind="footage" label="Raw footage" hint="Videos or photos. More than the voiceover length works best." accept={VIDEO} />
          {clips.length > 0 && <details><summary>Pick from the footage library ({old.length} picked)</summary><ul className="rows">{clips.map((f) => <li key={f.id}><label className="tick"><input type="checkbox" checked={old.includes(f.id)} onChange={() => toggle(old, setOld, f.id)} /><span>{f.name}</span></label></li>)}</ul></details>}
          <Drop ups={ups} kind="voice" label="Voiceover" hint="One speaker. Its length decides the reel’s length." accept={AUDIO} />
          <Drop ups={ups} kind="music" label="Song or music" hint="Up to 4. Arjuna picks the best fit." accept={AUDIO} />
          {music.length > 0 && <details><summary>Pick from the music shelf ({shelf.length} picked)</summary><ul className="rows">{music.map((f) => <li key={f.id}><label className="tick"><input type="checkbox" checked={shelf.includes(f.id)} onChange={() => toggle(shelf, setShelf, f.id)} /><span>{f.name}</span></label></li>)}</ul></details>}
          <Drop ups={ups} kind="beat" label="Plain beat (optional)" hint="Used in the copyright-safe version. Without it, the app makes a simple beat." accept={AUDIO} many={false} />
          <Drop ups={ups} kind="sample" label="Two sample reels" hint={b?.style ? 'This brand already has a style. Add samples only to change it.' : 'Reels whose style you like'} accept="video/*" />
        </div>
        <div className="card">
          <h2>Instructions</h2>
          <Field label="Job name"><input value={title} placeholder={b ? `${b.name} reel` : ''} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field label="What do you want?" hint="You can name exact times, like: at 0:12 cut her out, black and white, pop her forward"><textarea rows={7} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></Field>
          <label className="tick"><input type="checkbox" checked={fest.on} onChange={(e) => setFest({ ...fest, on: e.target.checked })} /><span>This is a festival reel</span></label>
          {fest.on && <div className="nest"><Field label="Which festival?"><input value={fest.name} placeholder="Pongal" onChange={(e) => setFest({ ...fest, name: e.target.value })} /></Field><Field label="What to show" hint="The app can draw a pot, sugarcane, lamps, kolam, flowers, crackers and stars"><input value={fest.elements} placeholder="pot, sugarcane" onChange={(e) => setFest({ ...fest, elements: e.target.value })} /></Field></div>}
          <label className="tick"><input type="checkbox" checked={captions} onChange={(e) => setCaptions(e.target.checked)} /><span>Show captions for the voiceover</span></label>
          <Field label="Quality"><select value={mode} onChange={(e) => setMode(e.target.value)}><option value="normal">Normal: best plan and closest watching</option><option value="cheap">Cheaper: lighter AI for simple reels</option></select></Field>
          <Field label="Cost limit for this job, in rupees" hint="The job pauses before it passes this"><input inputMode="numeric" value={cap} onChange={(e) => setCap(e.target.value.replace(/[^\d]/g, ''))} /></Field>
          <Act kind="main" disabled={!ready} run={async () => {
            const r = await api<{ id: string }>('POST', '/jobs', { brand_id: brand, title, cap_inr: Number(cap), input: { footage: [...ids('footage'), ...old], voice: ids('voice'), music: [...ids('music'), ...shelf], samples: ids('sample'), beat: ids('beat'), prompt, festival: fest, mode, captions } });
            go('/jobs/' + r.id);
          }}>Give it to the team</Act>
          {!ready && <p className="muted">{moving ? 'Files are still uploading. Keep this page open; if the internet drops, it carries on by itself.' : !hasFootage ? 'Add footage to start.' : 'Add a voiceover to start.'}</p>}
        </div>
      </div>
    </>
  );
}
