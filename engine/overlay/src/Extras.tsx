import { AbsoluteFill, Img, useCurrentFrame } from 'remotion';
import type { CSSProperties } from 'react';
import { ACCENT, fontOf, layout, PLAIN, widthOf } from './fonts';
import { counting, edge, F, face, hasNumber, letters, Mid, mixHex, on, outExpo, type Overlay, type Props, ramp, sp } from './shared';

const Seal = ({ spin, fill, r = 86, n = 40 }: { spin: number; fill: string; r?: number; n?: number }) => (
  <path transform={`rotate(${spin})`} fill={fill} d={Array.from({ length: n }, (_, i) => { const q = i % 2 ? r : 99, a = (i / n) * Math.PI * 2; return `${i ? 'L' : 'M'}${Math.cos(a) * q} ${Math.sin(a) * q}`; }).join('') + 'Z'} />
);

/** Every text and graphic that sits on the picture for a moment. */
export function Extra({ p, o }: { p: Props; o: Overlay }) {
  const frame = useCurrentFrame();
  const n = F(o.e - o.s);
  const s = sp(frame, 'bounce');
  const out = ramp(frame, n - 6, n, 1, 0);
  const f = fontOf(p.style.font);
  const { primary, accent, text, dark } = p.style.palette;
  const base: CSSProperties = { ...face(f), textAlign: 'center' };
  const words = o.text.split(/\s+/).filter(Boolean);
  const up = (x: string) => (p.style.caps ? x.toUpperCase() : x);

  switch (o.type) {
    case 'sticker': {
      if (!o.img) return null;
      const d = sp(frame, 'slam');
      const edgeW = 7;
      return <Mid y={o.y}><Img src={o.img} style={{ maxWidth: 440, maxHeight: 380, opacity: Math.min(1, d * 3) * out, transform: `scale(${1.6 - 0.6 * d + (1 - out) * 0.2}) rotate(${(1 - d) * -26 + Math.sin(frame / 14) * 2.5 - 4}deg)`, filter: `${[0, 1, 2, 3, 4, 5, 6, 7].map((i) => `drop-shadow(${(Math.cos((i * Math.PI) / 4) * edgeW) / 2}px ${(Math.sin((i * Math.PI) / 4) * edgeW) / 2}px 0 #fff)`).slice(0, 8).join(' ')} drop-shadow(0 ${14 + (1 - d) * 60}px ${22 + (1 - d) * 40}px rgba(0,0,0,.45))` }} /></Mid>;
    }
    case 'label': {
      const bar = outExpo(frame / 9), open = outExpo((frame - 4) / 11), shut = 1 - ramp(frame, n - 8, n);
      return <Mid y={o.y}><div style={{ display: 'flex', alignItems: 'stretch', clipPath: `inset(-20% ${100 - 100 * shut}% -20% 0)` }}>
        <div style={{ width: 12, background: primary, transform: `scaleY(${bar})`, borderRadius: 6 }} />
        <div style={{ clipPath: `inset(0 ${100 - 100 * open}% 0 0)` }}><div style={{ ...base, fontFamily: PLAIN, fontStretch: undefined, letterSpacing: 0, fontWeight: 700, fontSize: 46, color: '#fff', background: `linear-gradient(90deg, ${dark}F2, ${dark}B8)`, padding: '16px 38px 16px 26px', borderRadius: '0 18px 18px 0', transform: `translateX(${(1 - open) * -60}px)`, whiteSpace: 'nowrap' }}>{o.text}</div></div>
      </div></Mid>;
    }
    case 'badge': {
      const { size } = layout(words, f, 600, 138, 2, 54);
      const ink = on(accent, dark);
      const count = hasNumber(o.text) ? outExpo(ramp(frame, 3, Math.min(24, n * 0.55))) : 1;
      const wide = Math.max(...layout(words, f, 600, 138, 2, 54).rows.map((r) => widthOf(r.map((k) => words[k]).join(' '), size, f.family, f.weight, f.stretch)));
      const D = Math.max(330, Math.min(620, wide + 190));
      return (
        <Mid y={o.y}>
          <div style={{ position: 'relative', width: D, height: D * 0.72, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', transform: `scale(${(0.2 + 0.8 * s) * (1 + 0.02 * Math.sin(frame / 5)) * (0.7 + 0.3 * out)}) rotate(${-7 + (1 - s) * -50}deg)`, opacity: out }}>
            <svg viewBox="-100 -100 200 200" preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', filter: 'drop-shadow(0 16px 26px rgba(0,0,0,.5))', overflow: 'visible' }}>
              <Seal spin={-frame * 0.5} fill={mixHex(accent, '#000000', 0.28)} r={90} n={36} />
              <g transform="scale(.94)"><Seal spin={frame * 0.6} fill={accent} /></g>
              <ellipse rx={74} ry={74} fill="none" stroke={ink} strokeOpacity={0.55} strokeWidth={1.4} strokeDasharray="3 3" transform={`rotate(${frame * 0.9})`} />
            </svg>
            <div style={{ ...base, position: 'relative', fontSize: size, lineHeight: f.line * 0.95, color: ink, whiteSpace: 'nowrap', transform: `scale(${1 + 0.1 * Math.max(0, 1 - Math.abs(frame - Math.min(24, n * 0.55)) / 4)})` }}>{layout(words, f, 600, 138, 2, 54).rows.length > 1 ? <span style={{ whiteSpace: 'normal' }}>{counting(o.text, count)}</span> : counting(o.text, count)}</div>
            {o.sub && <div style={{ position: 'relative', fontFamily: PLAIN, fontWeight: 700, fontSize: 38, textAlign: 'center', color: ink }}>{o.sub}</div>}
          </div>
        </Mid>
      );
    }
    case 'counter': {
      const { size } = layout([up(o.text)], f, 860, 250, 1, 80);
      const end = Math.min(28, n * 0.6);
      const c = hasNumber(o.text) ? outExpo(ramp(frame, 1, end) * 0.9 + (frame >= end ? 0.1 : 0)) : 1;
      const now = counting(up(o.text), frame >= end ? 1 : c);
      const kick = Math.max(0, 1 - Math.abs(frame - end - 1) / 4);
      return <Mid y={o.y}><div style={{ ...base, opacity: Math.min(1, frame / 3) * out, transform: `scale(${1 + 0.12 * kick})` }}>
        <div style={{ display: 'flex', justifyContent: 'center', fontSize: size, lineHeight: 1.08, color: primary, whiteSpace: 'pre' }}>
          {letters(now).map((d, i) => /\d/.test(d) ? <span key={i} style={{ display: 'inline-block', minWidth: widthOf('0', size, f.family, f.weight, f.stretch), transform: `translateY(${frame < end ? Math.sin(frame * 2.1 + i * 1.7) * size * 0.05 : 0}px)`, filter: frame < end - 5 ? 'blur(1.6px)' : undefined, ...edge(size, dark) }}>{d}</span> : <span key={i} style={edge(size, dark)}>{d}</span>)}
        </div>
        {o.sub && <div style={{ display: 'inline-block', marginTop: 6, fontFamily: PLAIN, fontStretch: 'normal', letterSpacing: 0, fontWeight: 700, fontSize: 48, lineHeight: 1.25, color: on(accent, dark), background: accent, padding: '6px 30px', borderRadius: 14, transform: `scale(${sp(frame - end, 'bounce')}) rotate(-2deg)` }}>{o.sub}</div>}
      </div></Mid>;
    }
    case 'kinetic': return <Kinetic p={p} o={o} />;
    case 'callout': {
      const [x, y] = (o.path && (o.path[Math.min(frame, o.path.length - 1)])) || [540, o.y];
      const right = (o.path?.[0]?.[0] ?? 540) < 540;
      const size = Math.min(50, (430 / (widthOf(o.text, 100, PLAIN, 700) / 100 + 0.1)));
      const w = Math.min(560, widthOf(o.text, size, PLAIN, 700) + 64);
      const L = outExpo((frame - 4) / 9), T = outExpo((frame - 9) / 10);
      const ex = right ? Math.min(x + 120, 1015 - w) : Math.max(x - 120, 65 + w), ey = Math.max(330, y - 190);
      return <AbsoluteFill style={{ opacity: out }}>
        <svg viewBox="0 0 1080 1920" width={1080} height={1920} style={{ position: 'absolute', filter: 'drop-shadow(0 3px 8px rgba(0,0,0,.6))' }}>
          <circle cx={x} cy={y} r={16 + 34 * ((frame % 24) / 24)} fill="none" stroke={primary} strokeWidth={4} opacity={1 - (frame % 24) / 24} />
          <circle cx={x} cy={y} r={15 * s} fill={primary} stroke="#fff" strokeWidth={5} />
          <path d={`M${x} ${y} L${ex} ${ey} L${ex + (right ? w : -w)} ${ey}`} fill="none" stroke="#fff" strokeWidth={5} strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - L} />
        </svg>
        <div style={{ position: 'absolute', left: right ? ex : ex - w, top: ey - size * 1.75, width: w, clipPath: `inset(0 0 ${100 - T * 100}% 0)`, textAlign: 'center', fontFamily: PLAIN, fontWeight: 700, fontSize: size, lineHeight: 1.6, color: '#fff', textShadow: '0 2px 14px rgba(0,0,0,.95), 0 0 4px rgba(0,0,0,.7)', whiteSpace: 'nowrap' }}>{o.text}</div>
      </AbsoluteFill>;
    }
    case 'glass': {
      const pts = o.text.split('|').map((x) => x.trim()).filter(Boolean).slice(0, 4);
      const e = outExpo(frame / 13), gap = Math.max(5, Math.min(14, (n * 0.5) / pts.length));
      return <Mid y={o.y}><div style={{ width: 820, boxSizing: 'border-box', padding: '34px 42px', borderRadius: 44, opacity: Math.min(1, e * 1.5) * out, transform: `perspective(1400px) translateY(${(1 - e) * 120}px) rotateX(${(1 - e) * -28}deg) scale(${0.94 + 0.06 * out})`, background: 'linear-gradient(135deg, rgba(255,255,255,.34), rgba(255,255,255,.13) 45%, rgba(255,255,255,.2))', boxShadow: '0 30px 70px rgba(0,0,0,.45), inset 0 2px 0 rgba(255,255,255,.75), inset 0 0 0 2px rgba(255,255,255,.28)', position: 'relative', overflow: 'hidden' }}>
        <div style={{ position: 'absolute', inset: 0, background: `${dark}8C`, zIndex: -1 }} />
        <div style={{ position: 'absolute', top: -200, bottom: -200, width: 150, left: -300 + ramp(frame, 6, 34) * 1500, background: 'linear-gradient(90deg, transparent, rgba(255,255,255,.35), transparent)', transform: 'rotate(18deg)' }} />
        {o.sub && <div style={{ ...base, textAlign: 'left', fontSize: layout(o.sub.split(' '), f, 720, 62, 1, 36).size, color: primary, marginBottom: 14, whiteSpace: 'nowrap' }}>{o.sub}</div>}
        {pts.map((x, i) => { const q = sp(frame - 6 - i * gap, 'snap'), tick = ramp(frame, 10 + i * gap, 17 + i * gap); return (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 22, padding: '9px 0', opacity: Math.min(1, q * 1.6), transform: `translateX(${(1 - q) * 70}px)` }}>
            <svg viewBox="0 0 40 40" width={58} height={58} style={{ flexShrink: 0 }}><circle cx={20} cy={20} r={19 * q} fill={primary} /><path d="M11 21 L18 28 L30 13" fill="none" stroke={on(primary, dark)} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - tick} /></svg>
            <span style={{ fontFamily: PLAIN, fontWeight: 700, fontSize: Math.min(48, 640 / (widthOf(x, 100, PLAIN, 700) / 100 + 0.01)), lineHeight: 1.3, color: '#fff', textShadow: '0 2px 10px rgba(0,0,0,.45)', whiteSpace: 'nowrap' }}>{x}</span>
          </div>); })}
      </div></Mid>;
    }
    case 'ribbon': {
      const run = Array.from({ length: 12 }, () => up(o.text)).join('   ✦   ');
      const strip = (bg: string, rot: number, dir: number, y: number, d: number) => { const e = outExpo((frame - d) / 12); return (
        <div style={{ position: 'absolute', left: -260, width: 1600, top: y, height: 118, background: bg, transform: `rotate(${rot}deg) translateX(${dir * (1 - e) * 1700 - dir * (1 - out) * 300}px)`, opacity: out, boxShadow: '0 16px 40px rgba(0,0,0,.42)', overflow: 'hidden', display: 'flex', alignItems: 'center' }}>
          <div style={{ ...base, whiteSpace: 'pre', fontSize: 74, lineHeight: 1.2, color: on(bg, dark), transform: `translateX(${dir > 0 ? -900 + frame * 5.5 : -frame * 5.5}px)` }}>{run}</div>
        </div>); };
      return <AbsoluteFill style={{ overflow: 'hidden' }}>{strip(accent, 7, 1, o.y - 70, 3)}{strip(primary, -5, -1, o.y - 40, 0)}</AbsoluteFill>;
    }
    case 'stamp': {
      const d = sp(frame, 'slam');
      const { size, rows } = layout(words.map((w) => w.toUpperCase()), f, 560, 120, 2, 50);
      const jolt = frame > 4 && frame < 10 ? Math.sin(frame * 5) * (10 - frame) * 0.8 : 0;
      return <Mid y={o.y}><div style={{ opacity: Math.min(0.96, frame / 3) * out, transform: `translate(${jolt}px, ${-jolt}px) scale(${2.6 - 1.6 * d}) rotate(-11deg)`, filter: `url(#worn${Math.round(o.s * 100)}) ${d < 0.8 ? `blur(${(1 - d) * 10}px)` : ''} drop-shadow(0 0 1px rgba(255,255,255,.6))`, background: 'rgba(255,255,255,.93)', borderRadius: 26, padding: 14 }}>
        <svg width={0} height={0} style={{ position: 'absolute' }}><filter id={`worn${Math.round(o.s * 100)}`} x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="0.035 0.05" numOctaves={3} seed={7} result="t" /><feColorMatrix in="t" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -9 7.6" result="m" /><feComposite in="SourceGraphic" in2="m" operator="in" /></filter></svg>
        <div style={{ ...base, border: `9px solid ${accent}`, outline: `3px solid ${accent}`, outlineOffset: -22, borderRadius: 18, padding: '30px 54px', color: accent, fontSize: size, lineHeight: f.line * 0.95 }}>{rows.map((r, i) => <div key={i} style={{ whiteSpace: 'nowrap' }}>{r.map((k) => words[k].toUpperCase()).join(' ')}</div>)}{o.sub && <div style={{ fontFamily: PLAIN, fontStretch: 'normal', fontWeight: 700, fontSize: 34, lineHeight: 1.3 }}>{o.sub}</div>}</div>
      </div></Mid>;
    }
    case 'search': {
      const cs = letters(o.text), e = sp(frame, 'snap');
      const k = Math.floor(ramp(frame, 5, Math.max(12, Math.min(n * 0.6, 5 + cs.length * 1.6))) * cs.length);
      const size = Math.min(52, 660 / (widthOf(o.text, 100, PLAIN, 600) / 100 + 0.2));
      const tap = ramp(frame, n * 0.72, n * 0.72 + 5) - ramp(frame, n * 0.72 + 5, n * 0.72 + 11);
      return <Mid y={o.y}><div style={{ width: 900, height: 132, boxSizing: 'border-box', display: 'flex', alignItems: 'center', gap: 22, padding: '0 18px 0 40px', borderRadius: 66, background: '#fff', boxShadow: '0 24px 60px rgba(0,0,0,.45)', opacity: Math.min(1, e * 2) * out, transform: `scale(${0.8 + 0.2 * e}, ${0.7 + 0.3 * e})` }}>
        <span style={{ flex: 1, fontFamily: PLAIN, fontWeight: 600, fontSize: size, color: '#1b1b1f', whiteSpace: 'pre' }}>{cs.slice(0, k).join('')}<span style={{ opacity: Math.floor(frame / 8) % 2 && k === cs.length ? 0 : 1, color: accent }}>|</span></span>
        <span style={{ width: 98, height: 98, borderRadius: 49, background: primary, display: 'grid', placeItems: 'center', transform: `scale(${1 - 0.16 * tap})`, boxShadow: `0 0 0 ${tap * 16}px ${primary}55` }}><svg viewBox="0 0 24 24" width={50} height={50} fill="none" stroke={on(primary, dark)} strokeWidth={3} strokeLinecap="round"><circle cx={10.5} cy={10.5} r={6.5} /><path d="M15.5 15.5 L21 21" /></svg></span>
      </div></Mid>;
    }
    case 'compare': {
      // Follows the slider that the picture layer draws at the same time.
      const q = frame / n;
      const a = ramp(q, 0.02, 0.1) * ramp(q, 0.62, 0.74, 1, 0), b = ramp(q, 0.3, 0.42);
      const chip = (t: string, bg: string, side: CSSProperties, v: number) => <div style={{ position: 'absolute', top: o.y, ...side, opacity: v, transform: `translateY(${(1 - v) * -26}px)`, fontFamily: PLAIN, fontWeight: 700, fontSize: 48, lineHeight: 1.3, color: on(bg, dark), background: bg, padding: '10px 32px', borderRadius: 40, boxShadow: '0 10px 28px rgba(0,0,0,.4)' }}>{t}</div>;
      return <AbsoluteFill>{chip(o.text, '#FFFFFF', { right: 65 }, a)}{chip(o.sub, primary, { left: 65 }, b)}</AbsoluteFill>;
    }
  }
  // Key word: slams in, throws a ring, and a brush line draws itself underneath.
  const { size, rows } = layout(words.map(up), f, 900, 184, 2, 70);
  const d = sp(frame, 'slam');
  const brush = outExpo((frame - 6) / 12);
  return <Mid y={o.y}><div style={{ ...base, position: 'relative', fontSize: size, lineHeight: f.line * 0.95, color: primary, transform: `scale(${(2.3 - 1.3 * d) * (1 + 0.03 * (frame / n))}) rotate(${-3 + (1 - d) * 6}deg)`, opacity: Math.min(1, d * 2.4) * out, filter: d < 0.85 ? `blur(${(1 - d) * 18}px)` : undefined, ...edge(size, dark) }}>
    <svg viewBox="0 0 400 60" preserveAspectRatio="none" style={{ position: 'absolute', left: '-3%', width: '106%', bottom: -size * 0.16, height: size * 0.34, overflow: 'visible' }}><path d="M6 38 C90 18 250 10 394 24 C300 24 200 34 120 50" fill="none" stroke={accent} strokeWidth={13} strokeLinecap="round" pathLength={1} strokeDasharray="1 1.2" strokeDashoffset={1.02 - brush * 1.02} style={{ filter: 'drop-shadow(0 3px 4px rgba(0,0,0,.45))' }} /></svg>
    {rows.map((r, i) => <div key={i} style={{ position: 'relative', whiteSpace: 'nowrap' }}>{r.map((k) => up(words[k])).join(' ')}</div>)}
  </div></Mid>;
}

/** The voice, written across the whole screen. Every few letters get a new layout and a new brand colour. */
function Kinetic({ p, o }: { p: Props; o: Overlay }) {
  const frame = useCurrentFrame();
  const t = o.s + frame / 30;
  const f = fontOf(p.style.font);
  const { primary, accent, dark } = p.style.palette;
  const ws = o.words ?? [];
  const groups: number[][] = [];
  ws.forEach((w, k) => { const g = groups.at(-1); if (g && g.length < 3 && g.reduce((a, x) => a + ws[x].w.length, 0) + w.w.length <= 13) g.push(k); else groups.push([k]); });
  const gi = Math.max(0, groups.findLastIndex((g) => t >= ws[g[0]].s - 0.07));
  const g = groups[gi];
  if (!g) return null;
  const start = gi === 0 ? 0 : F(ws[g[0]].s - 0.07 - o.s);
  const since = frame - start, n = F(o.e - o.s);
  const colours = [primary, dark, accent];
  const bg = colours[gi % 3], before = gi ? colours[(gi - 1) % 3] : null;
  const ink = on(bg, dark), hot = bg === dark ? primary : bg === primary ? dark : '#FFFFFF';
  const wipe = outExpo(since / 8), leave = ramp(frame, n - 7, n);
  const size = Math.min(330, ...g.map((k) => 930 / (widthOf(p.style.caps ? ws[k].w.toUpperCase() : ws[k].w, 100, f.family, f.weight, f.stretch) / 100 + 0.08)), 900 / (g.length * f.line * 0.9));
  const shape = [`inset(0 0 ${100 - wipe * 100}% 0)`, `inset(0 ${100 - wipe * 100}% 0 0)`, `circle(${wipe * 120}% at 50% 40%)`][gi % 3];
  return (
    <AbsoluteFill style={{ clipPath: leave > 0 ? `inset(${leave * 100}% 0 0 0)` : undefined }}>
      {before && <AbsoluteFill style={{ background: before }} />}
      <AbsoluteFill style={{ background: bg, clipPath: shape }}>
        <AbsoluteFill style={{ background: 'radial-gradient(circle at 50% 38%, rgba(255,255,255,.16), rgba(0,0,0,.2))' }} />
        <div style={{ position: 'absolute', left: 65, right: 65, top: 270, height: 980, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', transform: `scale(${1 + 0.0035 * since}) rotate(${gi % 2 ? 2 : -2}deg)` }}>
          {g.map((k, m) => {
            const q = sp((t - ws[k].s + 0.06) * 30, 'slam'), v = (gi + m) % 4;
            const w = p.style.caps ? ws[k].w.toUpperCase() : ws[k].w;
            const own = Math.min(size * (ws[k].hl ? 1.25 : 1), 930 / (widthOf(w, 100, f.family, f.weight, f.stretch) / 100 + 0.08));
            const move = [`scale(${2.4 - 1.4 * q})`, `translateX(${(1 - q) * -1100}px) skewX(${(1 - q) * 20}deg)`, `translateY(${(1 - q) * 420}px) rotate(${(1 - q) * 12}deg)`, `translateX(${(1 - q) * 1100}px) skewX(${(1 - q) * -20}deg)`][v];
            const soft = m === 1 && g.length > 2 && !ws[k].hl;
            return <div key={k} style={{ ...face(f), ...(soft ? { fontFamily: ACCENT, fontStyle: 'italic', fontWeight: 400 } : {}), fontSize: soft ? own * 0.8 : own, lineHeight: f.line * 0.9, color: ws[k].hl || (g.length > 1 && m === g.length - 1) ? hot : ink, opacity: q > 0.02 ? Math.min(1, q * 3) : 0, transform: move, filter: q < 0.85 ? `blur(${(1 - q) * 16}px)` : undefined, whiteSpace: 'nowrap' }}>{w}</div>;
          })}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

/** One or two huge words as a flat picture. The picture layer places it behind the subject. */
export const Title = ({ text, font }: { text: string; font: string }) => {
  const f = fontOf(font);
  const words = text.toUpperCase().split(/\s+/).filter(Boolean);
  const rows = words.length > 1 && text.length > 9 ? [words.slice(0, Math.ceil(words.length / 2)).join(' '), words.slice(Math.ceil(words.length / 2)).join(' ')] : [words.join(' ')];
  return <AbsoluteFill style={{ alignItems: 'center', justifyContent: 'center', ...face(f), color: '#fff', textAlign: 'center' }}>
    {rows.map((r, i) => { const size = Math.min(520, 1010 / (widthOf(r, 100, f.family, f.weight, f.stretch) / 100 + f.tight * r.length)); return <div key={i} style={{ fontSize: size, lineHeight: f.line * 0.86, whiteSpace: 'nowrap' }}>{r}</div>; })}
  </AbsoluteFill>;
};
