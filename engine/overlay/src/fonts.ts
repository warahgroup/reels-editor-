import { continueRender, delayRender } from 'remotion';
import '@fontsource/anton/400.css';
import '@fontsource/poppins/600.css';
import '@fontsource/poppins/800.css';
import '@fontsource/playfair-display/800.css';
import '@fontsource/lora/700.css';
import '@fontsource/caveat-brush/400.css';
import '@fontsource/kavivanar/400.css';
import '@fontsource/kalam/700.css';
import '@fontsource/baloo-2/800.css';
import '@fontsource/baloo-thambi-2/800.css';
import '@fontsource/mukta-malar/800.css';
import '@fontsource/noto-serif-tamil/800.css';
import '@fontsource/noto-serif-devanagari/800.css';
import '@fontsource/noto-sans-tamil/700.css';
import '@fontsource/noto-sans-devanagari/700.css';

/** One "feel" per brand, with a matching Tamil and Hindi face, so mixed-script lines still look like one design. */
export const FONTS: Record<string, { family: string; weight: number; tight: number; line: number }> = {
  poster: { family: "'Anton','Baloo Thambi 2','Baloo 2'", weight: 800, tight: 0.005, line: 1.16 },
  modern: { family: "'Poppins','Mukta Malar'", weight: 800, tight: -0.02, line: 1.2 },
  elegant: { family: "'Playfair Display','Noto Serif Tamil','Noto Serif Devanagari'", weight: 800, tight: -0.01, line: 1.22 },
  friendly: { family: "'Baloo 2','Baloo Thambi 2'", weight: 800, tight: -0.01, line: 1.14 },
  classic: { family: "'Lora','Noto Serif Tamil','Noto Serif Devanagari'", weight: 700, tight: -0.01, line: 1.24 },
  hand: { family: "'Caveat Brush','Kavivanar','Kalam'", weight: 700, tight: 0, line: 1.2 },
};
export const PLAIN = "'Poppins','Noto Sans Tamil','Noto Sans Devanagari',sans-serif";
export const fontOf = (k: string) => {
  const f = FONTS[k] ?? FONTS.modern;
  return { ...f, family: `${f.family},'Noto Sans Tamil','Noto Sans Devanagari','Noto Color Emoji',sans-serif` };
};

const wait = delayRender('fonts');
const SAMPLE = 'Aa₹0 அஆகு अआक';
Promise.all([...Object.values(FONTS).flatMap((f) => f.family.split(',').map((n) => document.fonts.load(`${f.weight} 40px ${n}`, SAMPLE))), document.fonts.load(`600 40px ${PLAIN}`, SAMPLE), document.fonts.load(`700 40px ${PLAIN}`, SAMPLE)])
  .then(() => continueRender(wait), () => continueRender(wait));

let ctx: CanvasRenderingContext2D | null = null;
export function widthOf(text: string, size: number, font: string, weight: number) {
  ctx ??= document.createElement('canvas').getContext('2d')!;
  ctx.font = `${weight} ${size}px ${font}`;
  return ctx.measureText(text).width;
}
/** Break words into lines that fit, shrinking the size until they do. */
export function layout(words: string[], font: { family: string; weight: number }, max: number, start: number, lines: number, min = 38) {
  for (let size = start; ; size -= 4) {
    const space = widthOf(' ', size, font.family, font.weight) + size * 0.1;
    const rows: number[][] = [[]];
    let x = 0;
    let tooWide = false;
    words.forEach((w, i) => {
      const ww = widthOf(w, size, font.family, font.weight) + size * 0.16;
      if (ww > max) tooWide = true;
      if (x + ww > max && rows.at(-1)!.length) { rows.push([]); x = 0; }
      rows.at(-1)!.push(i);
      x += ww + space;
    });
    if ((rows.length <= lines && !tooWide) || size <= min) return { size, rows };
  }
}
