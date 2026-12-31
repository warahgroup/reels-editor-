import { useCurrentFrame } from 'remotion';
import type { CSSProperties } from 'react';
import { ACCENT, fontOf, layout, widthOf } from './fonts';
import { edge, F, face, hasNumber, keyWord, Mid, on, outExpo, type Props, ramp, sp } from './shared';

/** The opening line, in five designs. Part of it is on screen from the very first frame, so the cover is never empty. */
export function Hook({ p }: { p: Props }) {
  const f0 = useCurrentFrame();
  const h = p.hook!;
  const f = fontOf(p.style.font);
  const raw = h.text.split(/\s+/).filter(Boolean);
  const words = raw.map((w) => (p.style.caps ? w.toUpperCase() : w));
  const key = keyWord(raw);
  const { primary, accent, text, dark } = p.style.palette;
  const N = F(h.e);
  const out = ramp(f0, N - 6, N, 1, 0);
  const first = raw.length > 1 && raw[0].length < 4 ? 1 : 0; // a lone “A” is no opening
  const at = (k: number, gap = 2.4) => (k <= first ? 1 : sp(f0 - k * gap, 'snap'));
  const wrap: CSSProperties = { ...face(f), color: text, textAlign: 'center', opacity: out, filter: out < 1 ? `blur(${(1 - out) * 14}px)` : undefined, transform: `scale(${(1 + 0.045 * (f0 / N)) * (1.12 - 0.12 * out)})` };

  if (h.design === 'stack' || h.design === 'tape') {
    const tape = h.design === 'tape';
    // Balanced rows, so that no single short word is left alone at the end.
    const max = Math.max(9, Math.ceil(words.join(' ').length / 3) + 1);
    const rows: number[][] = [];
    words.forEach((w, k) => { const r = rows.at(-1); const n = r ? r.reduce((a, x) => a + words[x].length + 1, 0) + w.length : 99; if (r && n <= max) r.push(k); else rows.push([k]); });
    const line = (r: number[]) => r.map((k) => words[k]).join(' ');
    const unit = rows.map((r) => Math.min(tape ? 118 : 230, (tape ? 800 : 900) / (widthOf(line(r), 100, f.family, f.weight, f.stretch) / 100 + 0.1)));
    const shrink = Math.min(1, 540 / unit.reduce((a, b) => a + b * f.line * (tape ? 1.12 : 0.88), 0));
    return (
      <Mid y={h.y}><div style={{ ...wrap, transform: `${wrap.transform} rotate(${tape ? 0 : -3}deg)` }}>
        {rows.map((r, n) => {
          const s = n === 0 ? Math.max(0.86, outExpo((f0 + 3) / 9)) : outExpo((f0 - n * 4) / 9);
          const size = unit[n] * shrink, hot = r.includes(key);
          if (tape) {
            const bg = hot ? primary : n % 2 ? accent : '#FFFFFF';
            return <div key={n} style={{ width: 'fit-content', margin: `${n ? -size * 0.08 : 0}px auto 0`, position: 'relative', zIndex: hot ? 2 : 1, transform: `translateX(${(1 - s) * (n % 2 ? 900 : -900)}px) rotate(${[-2.6, 1.8, -1.2, 2.2][n % 4]}deg)` }}>
              <div style={{ background: bg, color: on(bg, dark), fontSize: size, lineHeight: f.line, padding: `${size * 0.05}px ${size * 0.3}px`, whiteSpace: 'nowrap', boxShadow: '0 14px 34px rgba(0,0,0,.4)', clipPath: 'polygon(0 6%, 1.2% 0, 99% 2%, 100% 12%, 99.2% 50%, 100% 92%, 98.6% 100%, 1% 98%, 0 88%, .8% 50%)' }}>{line(r)}</div>
            </div>;
          }
          return <div key={n} style={{ fontSize: size, lineHeight: f.line * 0.88, whiteSpace: 'nowrap', clipPath: 'inset(-6% -20% -4% -20%)' }}><div style={{ transform: `translateY(${(1 - s) * 115}%) skewY(${(1 - s) * 6}deg)`, transformOrigin: '0 0', color: hot ? primary : text, ...edge(size, dark) }}>{line(r)}</div></div>;
        })}
      </div></Mid>
    );
  }

  // Numbers stay bold so they read at a glance; the longest other word takes the elegant face.
  const soft = raw.reduce((b, w, i) => (!hasNumber(w) && (b < 0 || w.length > raw[b].length) ? i : b), -1);
  // Hollow letters only suit Latin type: Tamil and Hindi shapes overlap inside.
  const hollow = (w: string) => !/[^\u0000-\u024F]/.test(w) && p.style.font !== 'friendly' && p.style.font !== 'hand';
  const { size, rows } = layout(words, f, h.design === 'mixed' ? 880 : 930, 138, 3, 58);
  return (
    <Mid y={h.y}>
      <div style={{ ...wrap, fontSize: size, lineHeight: f.line * 1.02, transform: `${wrap.transform} rotate(${h.design === 'plate' || !h.design ? -1.5 : 0}deg)` }}>
        {rows.map((r, n) => (
          <div key={n} style={{ whiteSpace: 'nowrap' }}>
            {r.map((k, m) => {
              const s = at(k);
              const base: CSSProperties = { display: 'inline-block', position: 'relative', marginRight: m < r.length - 1 ? '0.28em' : 0, opacity: Math.min(1, s * 2) };
              if (h.design === 'outline') {
                // Hollow letters fill with colour from below, one word after another.
                const fill = ramp(f0, 5 + k * 3, 14 + k * 3);
                const hot = k === key;
                return <span key={k} style={{ ...base, transform: `translateY(${(1 - s) * 50}px)` }}>
                  <span style={{ ...(hollow(words[k]) ? { color: 'transparent', WebkitTextStroke: `${Math.max(3, size * 0.035)}px ${hot ? primary : '#FFFFFF'}` } : { color: hot ? primary : '#FFFFFF', opacity: 0.45 }), filter: `drop-shadow(0 4px 14px rgba(0,0,0,.7)) drop-shadow(0 0 3px ${dark})` }}>{words[k]}</span>
                  <span style={{ position: 'absolute', left: 0, top: 0, color: hot ? primary : '#FFFFFF', clipPath: `inset(${100 - fill * 104}% -5% -5% -5%)`, ...edge(size, dark) }}>{words[k]}</span>
                </span>;
              }
              if (h.design === 'mixed' && k === soft) return <span key={k} style={{ ...base, fontFamily: ACCENT, fontStyle: 'italic', fontWeight: 400, fontSize: /[^\u0000-\u024F]/.test(words[k]) ? '0.82em' : '1.24em', lineHeight: 0.9, letterSpacing: '-0.01em', color: primary, transform: `scale(${0.8 + 0.2 * s}) rotate(${(1 - s) * -8}deg)`, ...edge(size * 0.8, dark) }}>{words[k]}</span>;
              const plate = k === key && words.length > 1 && h.design !== 'mixed';
              const ink: CSSProperties = h.design === 'mixed' && hasNumber(raw[k]) ? { color: primary } : {};
              return (
                <span key={k} style={{ ...base, transform: `translateY(${(1 - s) * 60}px) scale(${0.7 + 0.3 * s}) rotate(${(1 - s) * 8}deg)`, filter: s < 0.8 ? `blur(${(1 - s) * 8}px)` : undefined, ...(plate ? { color: on(primary, dark), padding: '0 0.16em' } : { ...ink, ...edge(size, dark) }) }}>
                  {plate && <span style={{ position: 'absolute', inset: '2% 0', background: primary, borderRadius: size * 0.12, boxShadow: '0 12px 34px rgba(0,0,0,.4)', transform: `scaleX(${outExpo((f0 - k * 2.4 + 3) / 9)}) rotate(-1deg)`, transformOrigin: '0 50%' }} />}
                  <span style={{ position: 'relative' }}>{words[k]}</span>
                </span>
              );
            })}
          </div>
        ))}
      </div>
    </Mid>
  );
}
