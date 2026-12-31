import type { CSSProperties, ReactNode } from 'react';
import { interpolate, spring } from 'remotion';
import { type Face } from './fonts';

export interface Word { w: string; s: number; e: number; hl?: boolean }
export interface Overlay { type: string; s: number; e: number; text: string; sub: string; img?: string; y: number; words?: Word[]; path?: [number, number][] }
export interface Props extends Record<string, unknown> {
  total: number; voice: number;
  style: { palette: { primary: string; accent: string; text: string; dark: string }; font: string; caps: boolean };
  brand: { name: string; logo?: string; phone: string; whatsapp: string; location: string; cta: string };
  hook: { text: string; y: number; e: number; design?: string } | null;
  captions: { style: string; lines: { s: number; e: number; y: number; words: Word[] }[] } | null;
  overlays: Overlay[];
  bug: boolean; end: boolean; endDesign?: string; festival: { name: string; elements: string } | null;
}

export const FPS = 30;
export const F = (s: number) => Math.round(s * FPS);
export const lum = (h: string) => { const n = parseInt(h.slice(1), 16); return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255; };
export const on = (bg: string, dark: string) => (lum(bg) > 0.55 ? dark : '#FFFFFF');
/** A dark edge behind the letters keeps them readable on any footage. */
export const edge = (size: number, dark: string): CSSProperties => ({ WebkitTextStroke: `${Math.round(size * 0.13)}px ${dark}`, paintOrder: 'stroke fill', textShadow: `0 ${size * 0.05}px ${size * 0.22}px rgba(0,0,0,.55)` } as CSSProperties);
export const Mid = ({ y, children }: { y: number; children: ReactNode }) => <div style={{ position: 'absolute', left: 65, width: 950, top: y, transform: 'translateY(-50%)', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>{children}</div>;
/** Springs by feel: snap for small things, slam for big ones, soft for quiet ones. */
export const sp = (frame: number, feel: 'snap' | 'slam' | 'soft' | 'bounce' = 'snap') =>
  spring({ frame, fps: FPS, config: { snap: { damping: 14, stiffness: 240, mass: 0.6 }, slam: { damping: 17, stiffness: 330, mass: 0.7 }, soft: { damping: 22, stiffness: 120, mass: 0.8 }, bounce: { damping: 9.5, stiffness: 190, mass: 0.7 } }[feel] });
export const ramp = (f: number, a: number, b: number, x = 0, y = 1) => interpolate(f, [a, b], [x, y], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
export const outExpo = (x: number) => (x >= 1 ? 1 : 1 - 2 ** (-9 * Math.max(0, x)));
export const face = (f: Face): CSSProperties => ({ fontFamily: f.family, fontWeight: f.weight, lineHeight: f.line, letterSpacing: `${f.tight}em`, fontStretch: f.stretch });
/** Letters as people see them: a Tamil or Hindi sign stays with its vowel. */
export const letters = (s: string) => [...new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(s)].map((x) => x.segment);
/** "₹1,499 only" at progress 0.5 -> "₹750 only". The last frame is always the exact text. */
export function counting(text: string, p: number) {
  const m = /[\d,]*\d(?:\.\d+)?/.exec(text);
  if (!m || p >= 1) return text;
  const v = parseFloat(m[0].replace(/,/g, ''));
  const dec = (m[0].split('.')[1] ?? '').length;
  const n = v * p;
  const shown = m[0].includes(',') ? Math.round(n).toLocaleString('en-IN') : n.toFixed(dec);
  return text.slice(0, m.index) + shown + text.slice(m.index + m[0].length);
}
export const hasNumber = (s: string) => /\d/.test(s);
export const keyWord = (raw: string[]) => { const n = raw.findIndex((w) => /\d/.test(w)); return n >= 0 ? n : raw.reduce((b, w, i) => (w.length > raw[b].length ? i : b), 0); };
export const mixHex = (a: string, b: string, t: number) => { const p = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); const [x, y] = [p(a), p(b)]; return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(',')})`; };
