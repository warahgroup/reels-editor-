import { useEffect, useState } from 'react';
import { api, day, go, raw, useLoad } from './api.ts';
import { Act, Field, Link, Loading, Note, Status } from './ui.tsx';
import { Drop, useUploads } from './Drop.tsx';
import type { Brand, BrandFull, Kit } from './types.ts';

const FONTS: [string, string][] = [['', 'Let the Style Scout choose'], ['poster', 'Poster: tall and heavy'], ['modern', 'Modern: clean and bold'], ['elegant', 'Elegant: fine and premium'], ['friendly', 'Friendly: round and warm'], ['classic', 'Classic: traditional'], ['hand', 'Handwritten']];
const LANGS: [string, string][] = [['tamil', 'Tamil (தமிழ்)'], ['english', 'English'], ['tanglish', 'Tanglish'], ['hindi', 'Hindi (हिन्दी)']];

export function Brands() {
  const { data, error } = useLoad<Brand[]>('/brands');
  const [name, setName] = useState('');
  if (!data) return <Loading error={error} />;
  return (
    <>
      <h1>Brands</h1>
      <p className="lead">Each brand keeps its own look, taste, footage and music. Nothing is shared between brands.</p>
      <div className="grid">{data.map((b) => (
        <Link key={b.id} to={`/brands/${b.id}`} className="card brand">
          {b.kit.logo ? <img src={raw(b.kit.logo)} alt="" /> : <span className="mono" style={{ background: b.kit.colours?.[0] ?? '#14595c' }}>{b.name[0]}</span>}
          <b>{b.name}</b><span className="muted">{b.style ? 'Style learned' : 'No style yet'}</span>
        </Link>))}
      </div>
      <form className="card inline" onSubmit={(e) => e.preventDefault()}><Field label="New brand"><input value={name} placeholder="Brand name" onChange={(e) => setName(e.target.value)} /></Field>
        <Act kind="main" disabled={!name.trim()} run={async () => { const r = await api<{ id: string }>('POST', '/brands', { name, kit: { text_lang: 'tamil' } }); go('/brands/' + r.id); }}>Add brand</Act></form>
    </>
  );
}

export function BrandPage({ id }: { id: string }) {
  const { data, error, reload } = useLoad<BrandFull>(`/brands/${id}`);
  const [kit, setKit] = useState<Kit>({});
  const [name, setName] = useState('');
  const [saved, setSaved] = useState(false);
  const ups = useUploads(id);
  useEffect(() => { if (data) { setKit(data.kit); setName(data.name); } }, [data?.id]);
  if (!data) return <Loading error={error} />;
  const set = (k: keyof Kit) => (e: { target: { value: string } }) => { setKit({ ...kit, [k]: e.target.value }); setSaved(false); };
  const cols = [...(kit.colours ?? []), '', ''].slice(0, 3);
  const save = async (extra: Partial<Kit> = {}) => {
    const k = { ...kit, ...extra };
    if (k.colours) k.colours = k.colours.filter(Boolean);
    await api('PUT', `/brands/${id}`, { name, kit: k }); setKit(k); setSaved(true); await reload();
  };
  const logo = ups.list.find((u) => u.kind === 'logo');
  const files = (k: string) => data.files.filter((f) => f.kind === k);
  const st = data.style;
  return (
    <>
      <p><Link to="/brands">Brands</Link></p>
      <h1>{data.name}</h1>
      <div className="two">
        <form className="card" onSubmit={(e) => e.preventDefault()}>
          <h2>Brand kit</h2>
          <Field label="Name"><input value={name} onChange={(e) => { setName(e.target.value); setSaved(false); }} /></Field>
          <Field label="What they do" hint="One line, for example: wall painting artist, custom murals for homes"><input value={kit.about ?? ''} onChange={set('about')} /></Field>
          <Field label="Text language on screen"><select value={kit.text_lang ?? 'english'} onChange={set('text_lang')}>{LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <div className="field"><span>Colours</span><div className="btns">{cols.map((c, i) => <span key={i} className="swatch"><input type="color" aria-label={`Colour ${i + 1}`} value={c || '#cccccc'} onChange={(e) => { const n = [...cols]; n[i] = e.target.value; setKit({ ...kit, colours: n }); setSaved(false); }} />{c ? <button type="button" className="btn small" onClick={() => { setKit({ ...kit, colours: cols.filter((_, x) => x !== i) }); setSaved(false); }}>Clear</button> : <small>not set</small>}</span>)}</div></div>
          <Field label="Letter style"><select value={kit.font ?? ''} onChange={set('font')}>{FONTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="Words that must be spelled this way" hint="Names, areas and product names, with commas"><input value={kit.must_words ?? ''} onChange={set('must_words')} /></Field>
          <Field label="Phone"><input inputMode="tel" value={kit.phone ?? ''} onChange={set('phone')} /></Field>
          <Field label="WhatsApp" hint="Leave empty if it is not used"><input inputMode="tel" value={kit.whatsapp ?? ''} onChange={set('whatsapp')} /></Field>
          <Field label="Location"><input value={kit.location ?? ''} onChange={set('location')} /></Field>
          <Field label="Call to action" hint="For example: Call now for a free quote"><input value={kit.cta ?? ''} onChange={set('cta')} /></Field>
          <div className="act-row"><Act kind="main" run={() => save()}>Save brand kit</Act>{saved && <span className="muted">Saved</span>}</div>
        </form>
        <div>
          <div className="card"><h2>Logo</h2>
            {kit.logo && <img className="logo-big" src={raw(kit.logo)} alt={`${data.name} logo`} />}
            <Drop ups={ups} kind="logo" label="Logo file" hint="PNG with a clear background looks best" accept="image/png,image/jpeg,image/webp" many={false} />
            {logo?.status === 'ready' && logo.id !== kit.logo && <Act kind="main" run={() => save({ logo: logo.id })}>Use this logo</Act>}
          </div>
          <div className="card"><h2>Style sheet</h2>
            {st ? <>
              <p>{st.look}</p>
              <div className="pal">{Object.entries(st.palette).map(([k, v]) => <span key={k} style={{ background: v }} title={k} />)}</div>
              <p className="muted">Letters: {st.font}. Captions: {st.caption}. About {st.shot_seconds} seconds a shot. Transitions: {st.transitions.join(', ')}. {st.from === 'samples' ? 'Learned from the sample reels.' : st.from === 'measured' ? 'Only pace and colour were measured; a Gemini key gives a full study.' : 'Standard style, no samples studied yet.'}</p>
              <Act confirm="Yes, forget the style" run={async () => { await api('PUT', `/brands/${id}`, { clear_style: true }); await reload(); }}>Forget style</Act>
            </> : <p className="muted">Subhadra writes this from the two sample reels in the first job.</p>}
          </div>
          <div className="card"><h2>What the team learned</h2>
            {data.taste.length ? <ul className="rows">{data.taste.slice(0, 25).map((t) => <li key={t.id}><span>{t.text} <span className="muted">{day(t.ts)}</span></span><Act kind="small" run={async () => { await api('DELETE', '/taste/' + t.id); await reload(); }}>Forget</Act></li>)}</ul> : <p className="muted">Your ticks, comments and results for this brand collect here.</p>}
          </div>
        </div>
      </div>
      <div className="two">
        <div className="card"><h2>Footage library</h2><Files list={files('footage')} empty="Footage from every job is kept here and reused when a job is short of shots." reload={reload} /></div>
        <div className="card"><h2>Music shelf</h2><Files list={files('music')} empty="Songs you upload are kept here, so next time you can just pick one." reload={reload} audio /></div>
      </div>
      <div className="card"><h2>Jobs</h2>{data.jobs.length ? <ul className="rows">{data.jobs.map((j) => <li key={j.id}><Link to={`/jobs/${j.id}`}><b>{j.title}</b><span className="muted">{day(j.created_at)}</span></Link><Status s={j.status} /></li>)}</ul> : <p className="muted">No jobs yet. <Link to="/new">Start one</Link></p>}</div>
      <Act confirm="Yes, hide this brand" run={async () => { await api('DELETE', `/brands/${id}`); go('/brands'); }}>Remove brand</Act>
    </>
  );
}
function Files({ list, empty, reload, audio }: { list: BrandFull['files']; empty: string; reload: () => Promise<void>; audio?: boolean }) {
  if (!list.length) return <p className="muted">{empty}</p>;
  return <ul className="rows">{list.map((f) => <li key={f.id}><span><b>{f.name}</b>{audio ? <audio controls preload="none" src={raw(f.id)} /> : <span className="muted">{f.meta.shots ? `${f.meta.shots.length} moments logged` : 'Not read yet'}, {day(f.created_at)}</span>}</span><Act kind="small" confirm="Yes, delete" run={async () => { await api('DELETE', '/files/' + f.id); await reload(); }}>Delete</Act></li>)}</ul>;
}
