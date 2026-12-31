import { useCurrentFrame } from 'remotion';
import type { CSSProperties } from 'react';
import { fontOf, layout, widthOf } from './fonts';
import { edge, face, FPS, letters, Mid, on, outExpo, type Props, ramp, sp } from './shared';

export function Captions({ p }: { p: Props }) {
  const t = useCurrentFrame() / FPS;
  const c = p.captions!;
  const i = c.lines.findIndex((l, n) => t >= l.s - 0.05 && t < Math.min(l.e + 0.35, c.lines[n + 1]?.s ?? 1e9) - (c.lines[n + 1] ? 0.05 : 0));
  if (i < 0) return null;
  const l = c.lines[i];
  const f = fontOf(p.style.font);
  const words = l.words.map((w) => (p.style.caps ? w.w.toUpperCase() : w.w));
  const { primary, text, dark } = p.style.palette;
  const kind = c.style;
  const since = (s: number) => (t - s + 0.04) * FPS; // frames since a word started
  const said = (k: number) => t >= l.words[k].s - 0.04;
  const now = (k: number) => said(k) && (k === words.length - 1 || !said(k + 1));
  const enter = sp(since(l.s), 'snap');
  const live = 1 + 0.03 * ramp(t, l.s, l.e + 0.3); // the line never stands quite still

  if (kind === 'stack') {
    // Short rows, each as wide as the screen allows; the key word gets a row of its own.
    const rows: number[][] = [];
    words.forEach((w, k) => {
      const r = rows.at(-1);
      if (!r || l.words[k].hl || l.words[r[0]].hl || r.reduce((n, x) => n + words[x].length + 1, 0) + w.length > 11) rows.push([k]); else r.push(k);
    });
    while (rows.length > 3) { const a = rows.findIndex((r, n) => n < rows.length - 1 && !l.words[r[0]].hl && !l.words[rows[n + 1][0]].hl); rows[Math.max(0, a)].push(...rows.splice(Math.max(0, a) + 1, 1)[0]); }
    const unit = rows.map((r) => Math.min(l.words[r[0]].hl ? 210 : 150, 880 / (widthOf(r.map((k) => words[k]).join(' '), 100, f.family, f.weight, f.stretch) / 100 + 0.12)));
    const tall = unit.reduce((a, b) => a + b * f.line * 0.86, 0);
    const k0 = Math.min(1, 430 / tall);
    return (
      <Mid y={l.y}><div style={{ ...face(f), textAlign: 'center', transform: `scale(${live}) rotate(-1.5deg)` }}>
        {rows.map((r, n) => (
          <div key={n} style={{ fontSize: unit[n] * k0, lineHeight: f.line * 0.86, whiteSpace: 'nowrap' }}>
            {r.map((k, m) => { const s = sp(since(l.words[k].s), 'slam'); return <span key={k} style={{ display: 'inline-block', marginRight: m < r.length - 1 ? '0.24em' : 0, color: l.words[k].hl ? primary : text, opacity: said(k) ? 1 : 0, transform: `scale(${1.5 - 0.5 * s})`, filter: s < 0.9 ? `blur(${(1 - s) * 9}px)` : undefined, ...edge(unit[n] * k0, dark) }}>{words[k]}</span>; })}
          </div>
        ))}
      </div></Mid>
    );
  }

  const { size, rows } = layout(words, f, 930, kind === 'clean' ? 84 : 96, 2, 48);
  const GAP = 0.34;
  const wide = (k: number) => widthOf(words[k], size, f.family, f.weight, f.stretch) + f.tight * size * words[k].length;
  const plain: CSSProperties = { ...face(f), fontSize: size, color: text, textAlign: 'center', transform: `scale(${live})` };
  const gap = (r: number[], m: number) => (m < r.length - 1 ? `0 ${GAP}em 0 0` : '0');

  if (kind === 'marker') {
    return (
      <Mid y={l.y}><div style={plain}>
        {rows.map((r, n) => {
          const xs = r.reduce<number[]>((a, k, m) => [...a, m ? a[m - 1] + wide(r[m - 1]) + GAP * size : 0], []);
          const at = r.findIndex(now);
          const s = at >= 0 ? outExpo(since(l.words[r[at]].s) / 5) : 0;
          const from = at > 0 ? at - 1 : at;
          const x = at >= 0 ? xs[from] + (xs[at] - xs[from]) * s : 0, w = at >= 0 ? wide(r[from]) + (wide(r[at]) - wide(r[from])) * s : 0;
          return (
            <div key={n} style={{ position: 'relative', whiteSpace: 'nowrap', width: xs.at(-1)! + wide(r.at(-1)!), margin: '0 auto', padding: `${size * 0.04}px 0` }}>
              {at >= 0 && <div style={{ position: 'absolute', left: x - size * 0.15, top: size * 0.05, width: w + size * 0.3, bottom: size * 0.05, background: primary, borderRadius: size * 0.16, boxShadow: '0 8px 26px rgba(0,0,0,.4)', transform: `rotate(-1.2deg) scale(${at === 0 ? 0.8 + 0.2 * s : 1 + 0.08 * Math.sin(Math.PI * s)}, 1)` }} />}
              {r.map((k, m) => <span key={`${i}-${k}`} style={{ position: 'relative', display: 'inline-block', margin: gap(r, m), ...(now(k) ? { color: on(primary, dark), transform: 'scale(1.03)' } : edge(size, dark)) }}>{words[k]}</span>)}
            </div>
          );
        })}
      </div></Mid>
    );
  }

  if (kind === 'type') {
    const all = words.join(' ');
    const p01 = ramp(t, l.s - 0.05, Math.max(l.s + 0.25, l.words.at(-1)!.s + 0.12));
    const total = letters(all).length;
    let left = Math.round(total * p01);
    const blink = p01 < 1 || Math.floor(t * 3.2) % 2 === 0;
    return (
      <Mid y={l.y}><div style={{ ...plain, transform: 'none' }}>
        {rows.map((r, n) => {
          const cs = letters(r.map((k) => words[k]).join(' '));
          const show = Math.max(0, Math.min(cs.length, left));
          left -= cs.length + 1;
          const here = show > 0 && (left < 0 || n === rows.length - 1) ;
          return <div key={n} style={{ whiteSpace: 'pre', ...edge(size, dark) }}>{cs.slice(0, show).join('')}<span style={{ opacity: here && blink ? 1 : 0, color: primary, WebkitTextStroke: '0' }}>|</span><span style={{ opacity: 0 }}>{cs.slice(show).join('')}</span></div>;
        })}
      </div></Mid>
    );
  }

  if (kind === 'box') {
    const k = words.findLastIndex((_, n) => said(n));
    return (
      <Mid y={l.y}><div style={{ ...plain, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        {rows.map((r, n) => {
          const full = r.reduce((a, x, m) => a + wide(x) + (m ? GAP * size : 0), 0) + size * 0.72;
          const seen = r.filter((x) => x <= k);
          if (!seen.length) return <div key={n} style={{ height: size * f.line + size * 0.24 }} />;
          const wAt = (q: number) => r.slice(0, q).reduce((a, x, m) => a + wide(x) + (m ? GAP * size : 0), 0) + size * 0.72;
          const s = outExpo(since(l.words[seen.at(-1)!].s) / 5);
          const w = seen.length === 1 ? wAt(1) * (0.6 + 0.4 * s) : wAt(seen.length - 1) + (wAt(seen.length) - wAt(seen.length - 1)) * s;
          return (
            <div key={n} style={{ width: full, marginTop: n ? -size * 0.04 : 0 }}><div style={{ width: w, overflow: 'hidden', background: primary, color: on(primary, dark), borderRadius: size * 0.2, boxShadow: '0 12px 34px rgba(0,0,0,.35)' }}>
              <div style={{ whiteSpace: 'nowrap', width: full, padding: `${size * 0.12}px ${size * 0.36}px`, boxSizing: 'border-box', textAlign: 'left' }}>
                {r.map((x, m) => { const q = sp(since(l.words[x].s)); return <span key={x} style={{ display: 'inline-block', margin: gap(r, m), opacity: Math.min(1, q * 2), transform: `translateY(${(1 - q) * size * 0.4}px)`, ...(l.words[x].hl ? { textDecoration: 'underline', textDecorationThickness: size * 0.07, textUnderlineOffset: size * 0.1 } : {}) }}>{words[x]}</span>; })}
              </div>
            </div></div>
          );
        })}
      </div></Mid>
    );
  }

  return (
    <Mid y={l.y}>
      <div style={{ ...plain, ...(kind === 'clean' ? { opacity: enter, filter: enter < 0.97 ? `blur(${(1 - enter) * 14}px)` : undefined, letterSpacing: `${f.tight + (1 - enter) * 0.05}em`, textShadow: '0 3px 26px rgba(0,0,0,.75), 0 1px 6px rgba(0,0,0,.6)' } : {}) }}>
        {rows.map((r, n) => (
          <div key={n} style={{ whiteSpace: 'nowrap' }}>
            {r.map((k, m) => {
              const w = l.words[k];
              const q = sp(since(w.s), w.hl ? 'bounce' : 'snap');
              const big = w.hl ? 1.14 : 1;
              // `margin` is always set whole: mixing it with marginRight loses the gap when React reuses a word.
              const st: CSSProperties = { display: 'inline-block', position: 'relative', margin: w.hl ? (m < r.length - 1 ? '0 0.46em 0 0.12em' : '0 0 0 0.12em') : gap(r, m) };
              const ink = edge(size, dark);
              if (kind === 'clean') return <span key={`${i}-${k}`} style={{ ...st, color: w.hl ? primary : text }}>{words[k]}</span>;
              if (kind === 'slide') {
                const y = 1 - outExpo((since(l.s) - k * 1.6) / 9);
                return <span key={`${i}-${k}`} style={{ ...st, clipPath: 'inset(-12% -30% -6% -30%)' }}><span style={{ display: 'inline-block', color: w.hl ? primary : text, transform: `translateY(${y * 125}%) rotate(${y * 7}deg)`, transformOrigin: '0 100%', ...ink }}>{words[k]}</span></span>;
              }
              if (kind === 'karaoke') {
                const fill = ramp(t, w.s - 0.03, Math.max(w.s + 0.1, w.e));
                const lift = now(k) ? Math.sin(Math.min(1, since(w.s) / 5) * Math.PI * 0.5) : said(k) ? Math.max(0, 1 - (t - w.e) * 6) : 0;
                return <span key={`${i}-${k}`} style={{ ...st, transform: `translateY(${-lift * size * 0.09}px) scale(${1 + lift * 0.07})` }}><span style={ink}>{words[k]}</span><span style={{ position: 'absolute', left: 0, top: 0, color: primary, clipPath: `inset(-10% ${100 - fill * 104}% -10% -4%)` }}>{words[k]}</span></span>;
              }
              if (kind === 'glow') {
                const a = said(k) ? Math.min(1, since(w.s) / 3) : 0;
                const hot = now(k) ? 1 : 0.35;
                return <span key={`${i}-${k}`} style={{ ...st, color: w.hl && a ? primary : text, opacity: 0.32 + 0.68 * a, transform: `scale(${1 + 0.05 * a * hot})`, textShadow: a ? `0 0 ${size * 0.12}px ${primary}, 0 0 ${size * 0.5 * hot + 8}px ${primary}, 0 3px 14px rgba(0,0,0,.8)` : '0 3px 16px rgba(0,0,0,.8)' }}>{words[k]}</span>;
              }
              return <span key={`${i}-${k}`} style={{ ...st, color: w.hl ? primary : text, opacity: said(k) ? Math.min(1, q * 2.2) : 0, filter: q < 0.75 ? `blur(${(1 - q) * 10}px)` : undefined, transform: `translateY(${(1 - q) * size * 0.35}px) scale(${(0.55 + 0.45 * q) * big}) rotate(${(1 - q) * (k % 2 ? 9 : -9) + (w.hl ? -2 : 0)}deg)`, ...ink }}>{words[k]}</span>;
            })}
          </div>
        ))}
      </div>
    </Mid>
  );
}
