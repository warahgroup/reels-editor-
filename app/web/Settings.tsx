import { useEffect, useState } from 'react';
import { api, day, useLoad } from './api.ts';
import { Act, Field, Note } from './ui.tsx';
import type { Me } from './types.ts';

const KEYS: [string, string, string, string][] = [
  ['GEMINI_API_KEY', 'Gemini', 'Needed. The team sees footage, hears the voice and makes the plan with it.', 'https://aistudio.google.com/apikey'],
  ['OPENROUTER_API_KEY', 'OpenRouter', 'Optional. Free text models for discussions, so Gemini costs less.', 'https://openrouter.ai/settings/keys'],
  ['PEXELS_API_KEY', 'Pexels', 'Optional. Free stock photos and clips.', 'https://www.pexels.com/api/'],
  ['PIXABAY_API_KEY', 'Pixabay', 'Optional. Free drawings and stickers.', 'https://pixabay.com/api/docs/'],
];
export function Settings({ me, reload }: { me: Me; reload: () => void }) {
  const [s, setS] = useState(me.settings);
  const [ok, setOk] = useState(false);
  const set = (k: string, v: unknown) => { setS({ ...s, [k]: v }); setOk(false); };
  const text = (k: string, label: string, hint?: string) => <Field label={label} hint={hint}><input value={s[k]} onChange={(e) => set(k, e.target.value)} /></Field>;
  return (
    <>
      <h1>Settings</h1>
      {!me.engine && <Note tone="bad">The video engine is not connected yet. Run the Deploy step in GitHub, as the setup guide shows.</Note>}
      <div className="two">
        <div className="card"><h2>API keys</h2><p className="muted">Each key is tested, then locked on the server. It is never shown again.</p>{KEYS.map(([k, n, why, url]) => <Key key={k} id={k} name={n} why={why} url={url} has={me.keys[k]} reload={reload} />)}</div>
        <div>
          <div className="card"><h2>Costs</h2>
            <Field label="Cost limit per job of 3 reels, in rupees" hint="A job pauses before it passes this. You can change it per job."><input inputMode="numeric" value={s.cap_inr} onChange={(e) => set('cap_inr', e.target.value)} /></Field>
            <Field label="Rupees for one US dollar" hint="Used to show costs in rupees"><input inputMode="decimal" value={s.usd_inr} onChange={(e) => set('usd_inr', e.target.value)} /></Field>
            <Field label="Usual quality"><select value={s.mode} onChange={(e) => set('mode', e.target.value)}><option value="normal">Normal</option><option value="cheap">Cheaper</option></select></Field>
            <label className="tick"><input type="checkbox" checked={s.ai_images} onChange={(e) => set('ai_images', e.target.checked)} /><span>Make an image with AI when no stock image fits</span></label>
            <div className="act-row"><Act kind="main" run={async () => { setS(await api('PUT', '/settings', s)); setOk(true); reload(); }}>Save</Act>{ok && <span className="muted">Saved</span>}</div>
          </div>
          <Push on={s.notify} set={async (v) => { setS(await api('PUT', '/settings', { notify: v })); }} />
          <Playbook gem={me.keys.GEMINI_API_KEY} />
          <details className="card"><summary>AI model names</summary><p className="muted">Change these only if a provider retires a model. Save with the button under Costs.</p>{text('model_brain', 'Brain')}{text('model_watch', 'Watching and listening')}{text('model_lite', 'Cheap tasks and chat')}{text('model_text', 'Discussions on OpenRouter', 'Tried in this order')}{text('model_image', 'Images')}</details>
          <Act run={async () => { await api('POST', '/logout'); location.href = '/'; }}>Log out</Act>
        </div>
      </div>
    </>
  );
}
function Key({ id, name, why, url, has, reload }: { id: string; name: string; why: string; url: string; has: boolean; reload: () => void }) {
  const [v, setV] = useState('');
  const [msg, setMsg] = useState<{ ok: boolean; message: string } | null>(null);
  return (
    <div className="key">
      <div className="row"><b>{name}</b><span className={`status ${has ? 'ok' : ''}`}>{has ? 'Added' : 'Not added'}</span></div>
      <p className="muted">{why} <a href={url} target="_blank" rel="noreferrer">Get the key</a></p>
      <div className="inline"><input type="password" autoComplete="off" aria-label={`${name} key`} placeholder={has ? 'Paste a new key to replace it' : 'Paste the key'} value={v} onChange={(e) => setV(e.target.value)} />
        <Act disabled={!v.trim()} run={async () => { const r = await api<{ ok: boolean; message: string }>('PUT', '/keys/' + id, { value: v }); setMsg(r); if (r.ok) { setV(''); reload(); } }}>Test and save</Act>
        {has && <Act kind="small" confirm="Yes, remove" run={async () => { setMsg(await api('PUT', '/keys/' + id, { value: '' })); reload(); }}>Remove</Act>}</div>
      {msg && <Note tone={msg.ok ? 'good' : 'bad'}>{msg.message}</Note>}
    </div>
  );
}
const bytes = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
function Push({ on, set }: { on: boolean; set: (v: boolean) => Promise<void> }) {
  const can = 'serviceWorker' in navigator && 'PushManager' in window;
  const [here, setHere] = useState(false);
  const iphone = /iPhone|iPad/.test(navigator.userAgent);
  useEffect(() => { if (can) navigator.serviceWorker.ready.then((r) => r.pushManager.getSubscription()).then((s) => setHere(!!s)); }, []);
  return (
    <div className="card"><h2>Phone notifications</h2>
      <p className="muted">Open this page on your phone and turn them on there. You are told when the team needs your yes.</p>
      {!can ? <Note>{iphone ? 'On iPhone: tap Share, then Add to Home Screen. Open Reel Sabha from the home screen and come back here.' : 'This browser cannot show notifications. Try Chrome.'}</Note>
        : <Act kind={here ? '' : 'main'} run={async () => {
          if ((await Notification.requestPermission()) !== 'granted') throw new Error('Notifications are blocked. Allow them in the browser settings.');
          const reg = await navigator.serviceWorker.ready;
          const { key } = await api<{ key: string }>('GET', '/push');
          await (await reg.pushManager.getSubscription())?.unsubscribe();
          const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
          await api('POST', '/push', sub.toJSON()); setHere(true); if (!on) await set(true);
        }}>{here ? 'On for this device. Turn on again' : 'Turn on for this device'}</Act>}
      <label className="tick"><input type="checkbox" checked={on} onChange={(e) => void set(e.target.checked)} /><span>Send notifications</span></label>
    </div>
  );
}
function Playbook({ gem }: { gem: boolean }) {
  const { data, reload } = useLoad<{ text: string; source: string; ts: number }>('/playbook');
  const [msg, setMsg] = useState('');
  return <details className="card"><summary>Reels playbook</summary>{data && <><p className="muted">{data.source}, {day(data.ts)}. Chitrangada updates it every Monday morning.</p><pre>{data.text}</pre><Act disabled={!gem} run={async () => { setMsg((await api<{ message: string }>('POST', '/playbook/refresh')).message); await reload(); }}>Update now</Act>{msg && <Note>{msg}</Note>}</>}</details>;
}
