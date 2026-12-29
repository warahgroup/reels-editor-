import { useRef, useState } from 'react';
import { forgetUpload, mb, upload, type Upload } from './api.ts';

let seq = 0;
/** Holds the uploads for one form. Files start moving as soon as they are dropped. */
export function useUploads(brand: string) {
  const [, bump] = useState(0);
  const list = useRef<Upload[]>([]);
  const changed = () => bump((n) => n + 1);
  return {
    list: list.current,
    add(kind: string, files: File[], one = false) {
      if (one) { list.current.filter((u) => u.kind === kind).forEach((u) => { u.cancelled = true; }); list.current = list.current.filter((u) => u.kind !== kind); }
      for (const file of one ? files.slice(0, 1) : files) {
        const u: Upload = { key: ++seq, file, kind, brand, done: 0, status: 'going' };
        list.current = [...list.current, u];
        void upload(u, changed);
      }
      changed();
    },
    remove(u: Upload) { u.cancelled = true; if (u.status !== 'ready') forgetUpload(u); list.current = list.current.filter((x) => x !== u); changed(); },
    retry(u: Upload) { u.status = 'going'; u.error = ''; changed(); void upload(u, changed); },
  };
}
export type Uploads = ReturnType<typeof useUploads>;

export function Drop({ ups, kind, label, hint, accept, many = true, disabled }: { ups: Uploads; kind: string; label: string; hint: string; accept: string; many?: boolean; disabled?: boolean }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const mine = ups.list.filter((u) => u.kind === kind);
  const take = (f: FileList | null) => { if (f?.length) ups.add(kind, [...f], !many); };
  return (
    <div className={`drop ${over ? 'over' : ''} ${disabled ? 'off' : ''}`} onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled) take(e.dataTransfer.files); }}>
      <div className="row"><div><b>{label}</b><small>{hint}</small></div><button type="button" className="btn small" disabled={disabled} onClick={() => input.current?.click()}>{mine.length && !many ? 'Change' : 'Choose'}</button></div>
      <input ref={input} type="file" hidden accept={accept} multiple={many} aria-label={label} onChange={(e) => { take(e.target.files); e.target.value = ''; }} />
      {mine.map((u) => (
        <div key={u.key} className="up">
          <span className="name">{u.file.name}</span>
          <span className="muted">{u.status === 'ready' ? `${mb(u.file.size)}, uploaded` : u.status === 'failed' ? u.error : u.status === 'waiting' ? 'Waiting for the internet. It will carry on by itself.' : `${mb(u.done)} of ${mb(u.file.size)}`}</span>
          <span className="btns">{u.status === 'failed' && <button type="button" className="btn small" onClick={() => ups.retry(u)}>Try again</button>}<button type="button" className="btn small" onClick={() => ups.remove(u)} aria-label={`Remove ${u.file.name}`}>Remove</button></span>
          {u.status !== 'ready' && <progress max={u.file.size} value={u.done} />}
        </div>
      ))}
    </div>
  );
}
