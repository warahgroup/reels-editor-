import { AbsoluteFill, Easing, Img, interpolate, Sequence, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import type { CSSProperties, ReactNode } from 'react';
import { Festival } from './Festival';
import { fontOf, layout, PLAIN } from './fonts';

export interface Word { w: string; s: number; e: number; hl?: boolean }
export interface Props extends Record<string, unknown> {
  total: number; voice: number;
  style: { palette: { primary: string; accent: string; text: string; dark: string }; font: string; caps: boolean };
  brand: { name: string; logo?: string; phone: string; whatsapp: string; location: string; cta: string };
  hook: { text: string; y: number; e: number } | null;
  captions: { style: string; lines: { s: number; e: number; y: number; words: Word[] }[] } | null;
  overlays: { type: string; s: number; e: number; text: string; sub: string; img?: string; y: number }[];
  bug: boolean; end: boolean; festival: { name: string; elements: string } | null;
}

const F = (s: number) => Math.round(s * 30);
const lum = (h: string) => { const n = parseInt(h.slice(1), 16); return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255; };
const on = (bg: string, dark: string) => (lum(bg) > 0.55 ? dark : '#FFFFFF');
/** A dark edge behind the letters keeps them readable on any footage. */
const edge = (size: number, dark: string): CSSProperties => ({ WebkitTextStroke: `${Math.round(size * 0.13)}px ${dark}`, paintOrder: 'stroke fill', textShadow: `0 ${size * 0.05}px ${size * 0.22}px rgba(0,0,0,.55)` } as CSSProperties);
const Mid = ({ y, children }: { y: number; children: ReactNode }) => <div style={{ position: 'absolute', left: 65, width: 950, top: y, transform: 'translateY(-50%)', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>{children}</div>;

function Captions({ p }: { p: Props }) {
  const t = useCurrentFrame() / 30;
  const { fps } = useVideoConfig();
  const c = p.captions!;
  const i = c.lines.findIndex((l, n) => t >= l.s - 0.05 && t < Math.min(l.e + 0.35, c.lines[n + 1]?.s ?? 1e9) - (c.lines[n + 1] ? 0.05 : 0));
  if (i < 0) return null;
  const l = c.lines[i];
  const f = fontOf(p.style.font);
  const up = (s: string) => (p.style.caps ? s.toUpperCase() : s);
  const words = l.words.map((w) => up(w.w));
  const { size, rows } = layout(words, f, 930, 96, 2, 48);
  const { primary, text, dark } = p.style.palette;
  const enter = spring({ frame: (t - l.s + 0.05) * fps, fps, config: { damping: 16, stiffness: 210 } });
  const box = c.style === 'box';
  const wrap: CSSProperties = c.style === 'slide' ? { transform: `translateY(${(1 - enter) * 46}px)`, opacity: enter } : c.style === 'clean' ? { opacity: enter } : {};
  return (
    <Mid y={l.y}>
      <div style={{ ...wrap, fontFamily: f.family, fontWeight: f.weight, fontSize: size, lineHeight: f.line, letterSpacing: `${f.tight}em`, color: text, textAlign: 'center', ...(box ? { background: primary, color: on(primary, dark), padding: `${size * 0.12}px ${size * 0.36}px`, borderRadius: size * 0.22, transform: `scale(${0.9 + 0.1 * enter})` } : edge(size, dark)) }}>
        {rows.map((r, n) => (
          <div key={n} style={{ whiteSpace: 'nowrap' }}>
            {r.map((k, m) => {
              const w = l.words[k];
              const pop = spring({ frame: (t - w.s + 0.03) * fps, fps, config: { damping: 13, stiffness: 260, mass: 0.6 } });
              const now = t >= w.s - 0.03 && t < w.e + 0.05;
              // `margin` is always set whole: mixing it with marginRight loses the gap when React reuses a word.
              const st: CSSProperties = { display: 'inline-block', margin: m < r.length - 1 ? '0 0.34em 0 0' : '0' };
              if (c.style === 'pop') { st.transform = `scale(${0.6 + 0.4 * pop})`; st.opacity = Math.min(1, pop * 1.6); }
              if (c.style === 'karaoke' && now) { st.color = primary; st.transform = 'scale(1.06)'; }
              if (w.hl && !box) { st.color = primary; st.transform = `scale(${(c.style === 'pop' ? 0.6 + 0.4 * pop : 1) * 1.12})`; st.margin = m < r.length - 1 ? '0 0.44em 0 0.16em' : '0 0 0 0.16em'; }
              if (w.hl && box) st.textDecoration = 'underline';
              return <span key={`${i}-${k}`} style={st}>{words[k]}</span>;
            })}
          </div>
        ))}
      </div>
    </Mid>
  );
}

function Hook({ p }: { p: Props }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const h = p.hook!;
  const f = fontOf(p.style.font);
  const raw = h.text.split(/\s+/).filter(Boolean);
  const words = raw.map((w) => (p.style.caps ? w.toUpperCase() : w));
  const { size, rows } = layout(words, f, 930, 138, 3, 58);
  // The number, or else the longest word, carries the colour plate.
  const key = Math.max(raw.findIndex((w) => /\d/.test(w)), -1) >= 0 ? raw.findIndex((w) => /\d/.test(w)) : raw.reduce((b, w, i) => (w.length > raw[b].length ? i : b), 0);
  const { primary, text, dark } = p.style.palette;
  const out = interpolate(frame, [F(h.e) - 7, F(h.e)], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <Mid y={h.y}>
      <div style={{ opacity: out, transform: `scale(${1.06 - 0.06 * out}) rotate(-1.5deg)`, fontFamily: f.family, fontWeight: f.weight, fontSize: size, lineHeight: f.line * 1.02, letterSpacing: `${f.tight}em`, color: text }}>
        {rows.map((r, n) => (
          <div key={n} style={{ whiteSpace: 'nowrap', textAlign: 'center' }}>
            {r.map((k, m) => {
              // First word is already on screen at frame 0, so the cover frame and the first half second are never empty.
              const s = k === 0 ? 1 : spring({ frame: frame - k * 3, fps, config: { damping: 12, stiffness: 190, mass: 0.7 } });
              const plate = k === key && words.length > 1;
              return (
                <span key={k} style={{ display: 'inline-block', marginRight: m < r.length - 1 ? '0.28em' : 0, transform: `translateY(${(1 - s) * 60}px) scale(${0.7 + 0.3 * s})`, opacity: Math.min(1, s * 2), ...(plate ? { background: primary, color: on(primary, dark), padding: '0 0.16em', borderRadius: size * 0.12, boxShadow: '0 10px 30px rgba(0,0,0,.35)' } : edge(size, dark)) }}>{words[k]}</span>
              );
            })}
          </div>
        ))}
      </div>
    </Mid>
  );
}

function Extra({ p, o }: { p: Props; o: Props['overlays'][number] }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const n = F(o.e - o.s);
  const s = spring({ frame, fps, config: { damping: 11, stiffness: 170, mass: 0.8 } });
  const out = interpolate(frame, [n - 6, n], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const f = fontOf(p.style.font);
  const { primary, accent, text, dark } = p.style.palette;
  const base: CSSProperties = { fontFamily: f.family, fontWeight: f.weight, lineHeight: f.line, textAlign: 'center' };
  if (o.type === 'sticker') {
    if (!o.img) return null;
    return <Mid y={o.y}><Img src={o.img} style={{ maxWidth: 420, maxHeight: 380, opacity: out, transform: `scale(${s}) rotate(${Math.sin(frame / 14) * 3}deg)`, filter: 'drop-shadow(0 14px 22px rgba(0,0,0,.45))' }} /></Mid>;
  }
  if (o.type === 'label') {
    return <Mid y={o.y}><div style={{ ...base, fontFamily: PLAIN, fontWeight: 700, fontSize: 44, color: text, background: `${dark}D9`, borderLeft: `12px solid ${primary}`, padding: '14px 30px', transform: `translateX(${(s - 1) * 300}px)`, opacity: Math.min(1, s * 2) * out }}>{o.text}</div></Mid>;
  }
  const words = o.text.split(/\s+/).filter(Boolean);
  if (o.type === 'badge') {
    const { size } = layout(words, f, 640, 132, 2, 54);
    const spin = frame * 0.5;
    return (
      <Mid y={o.y}>
        <div style={{ position: 'relative', transform: `scale(${s * (1 + 0.025 * Math.sin(frame / 5))}) rotate(${-7 + (1 - s) * -30}deg)`, opacity: out, padding: '44px 78px', maxWidth: 860 }}>
          <svg viewBox="-100 -100 200 200" preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', filter: 'drop-shadow(0 14px 24px rgba(0,0,0,.45))' }}>
            <path transform={`rotate(${spin})`} fill={accent} d={Array.from({ length: 40 }, (_, i) => { const r = i % 2 ? 86 : 99, a = (i / 40) * Math.PI * 2; return `${i ? 'L' : 'M'}${Math.cos(a) * r} ${Math.sin(a) * r}`; }).join('') + 'Z'} />
          </svg>
          <div style={{ ...base, position: 'relative', fontSize: size, color: on(accent, dark) }}>{o.text}</div>
          {o.sub && <div style={{ position: 'relative', fontFamily: PLAIN, fontWeight: 700, fontSize: 38, textAlign: 'center', color: on(accent, dark) }}>{o.sub}</div>}
        </div>
      </Mid>
    );
  }
  const { size, rows } = layout(words, f, 930, 168, 2, 70);
  return <Mid y={o.y}><div style={{ ...base, fontSize: size, color: primary, transform: `scale(${1.5 - 0.5 * s})`, opacity: Math.min(1, s * 1.5) * out, ...edge(size, dark) }}>{rows.map((r, i) => <div key={i}>{r.map((k) => words[k]).join(' ')}</div>)}</div></Mid>;
}

function Bug({ p }: { p: Props }) {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 8, 78, 90], [0, 1, 1, 0], { extrapolateRight: 'clamp' });
  return (
    <div style={{ position: 'absolute', top: 280, left: 65, opacity: o * 0.95, display: 'flex', alignItems: 'center', gap: 14 }}>
      {p.brand.logo && <Img src={p.brand.logo} style={{ height: 58, maxWidth: 150, objectFit: 'contain', background: '#fff', borderRadius: 12, padding: 6 }} />}
      <span style={{ fontFamily: PLAIN, fontWeight: 700, fontSize: 34, color: '#fff', textShadow: '0 2px 12px rgba(0,0,0,.8)' }}>{p.brand.name}</span>
    </div>
  );
}

const ICON: Record<string, string> = {
  phone: 'M6.6 10.8a15 15 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z',
  chat: 'M12 3a9 9 0 0 0-7.7 13.6L3 21l4.5-1.2A9 9 0 1 0 12 3zm-3.4 5h1.7l.8 2-.9 1.1a7 7 0 0 0 2.8 2.7l1.2-1 2 .9v1.6c-3.8 1.6-9.2-3.6-7.6-7.3z',
  pin: 'M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.500a2.500 2.500 0 0 1 0 5z',
};
function EndCard({ p }: { p: Props }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = fontOf(p.style.font);
  const { primary, accent, dark } = p.style.palette;
  const b = p.brand;
  const at = (d: number) => spring({ frame: frame - d, fps, config: { damping: 15, stiffness: 150 } });
  const wipe = interpolate(frame, [0, 11], [0, 1], { extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) });
  const name = b.name.split(/\s+/);
  const { size } = layout(name, f, 900, 124, 2, 60);
  const cta = b.cta || (b.whatsapp && !b.phone ? 'WhatsApp us today' : b.phone ? 'Call now' : 'Message us today');
  const one = b.phone && b.whatsapp && b.phone.replace(/\D/g, '') === b.whatsapp.replace(/\D/g, '');
  const rows = [b.phone && ['phone', b.phone, one ? 'Call or WhatsApp' : ''], b.whatsapp && !one && ['chat', b.whatsapp, 'WhatsApp'], b.location && ['pin', b.location, '']].filter(Boolean) as [string, string, string][];
  return (
    <AbsoluteFill style={{ clipPath: `circle(${wipe * 125}% at 50% 40%)` }}>
      <AbsoluteFill style={{ background: `${dark}D6` }} />
      <div style={{ position: 'absolute', left: 65, right: 65, top: 270, height: 978, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 34 }}>
        {b.logo && <Img src={b.logo} style={{ maxHeight: 220, maxWidth: 420, objectFit: 'contain', background: '#fff', borderRadius: 32, padding: 22, transform: `scale(${at(3)})` }} />}
        <div style={{ fontFamily: f.family, fontWeight: f.weight, fontSize: size, lineHeight: f.line, color: '#fff', textAlign: 'center', transform: `translateY(${(1 - at(6)) * 50}px)`, opacity: at(6) }}>{b.name}</div>
        <div style={{ fontFamily: f.family, fontWeight: f.weight, fontSize: layout(cta.split(' '), f, 780, 78, 1, 40).size, lineHeight: f.line, background: primary, color: on(primary, dark), padding: '18px 54px', borderRadius: 24, transform: `scale(${at(11) * (1 + 0.02 * Math.sin(Math.max(0, frame - 24) / 5))})` }}>{cta}</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20, alignItems: 'flex-start' }}>
          {rows.map(([k, v, note], i) => (
            <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 22, opacity: at(16 + i * 4), transform: `translateX(${(1 - at(16 + i * 4)) * -60}px)` }}>
              <svg viewBox="0 0 24 24" width={76} height={76} style={{ background: accent, borderRadius: 20, padding: 15, flexShrink: 0 }}><path d={ICON[k]} fill={on(accent, dark)} /></svg>
              <span style={{ fontFamily: PLAIN, fontWeight: 700, fontSize: v.length > 28 ? 42 : 58, lineHeight: 1.2, color: '#fff' }}>{v}{note && <span style={{ display: 'block', fontSize: 34, fontWeight: 600, opacity: 0.85 }}>{note}</span>}</span>
            </div>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
}

export const Reel = (p: Props) => (
  <AbsoluteFill>
    {p.festival && (
      <>
        <Sequence durationInFrames={Math.max(F(p.hook?.e ?? 3), 75)}><Festival {...p.festival} colour={p.style.palette.primary} /></Sequence>
      </>
    )}
    {p.captions && <Sequence durationInFrames={Math.max(1, F(p.voice + 0.1))}><Captions p={p} /></Sequence>}
    {p.overlays.map((o, i) => <Sequence key={i} from={F(o.s)} durationInFrames={Math.max(1, F(o.e - o.s))}><Extra p={p} o={o} /></Sequence>)}
    {p.bug && <Sequence from={4} durationInFrames={92}><Bug p={p} /></Sequence>}
    {p.hook && <Sequence durationInFrames={F(p.hook.e)}><Hook p={p} /></Sequence>}
    {p.end && <Sequence from={F(p.voice)}><EndCard p={p} />{p.festival && <Festival {...p.festival} colour={p.style.palette.primary} />}</Sequence>}
  </AbsoluteFill>
);
