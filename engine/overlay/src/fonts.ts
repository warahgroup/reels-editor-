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
import '@fontsource/instrument-serif/400-italic.css';
import '@fontsource-variable/anek-tamil/wdth.css';
import '@fontsource-variable/anek-devanagari/wdth.css';
import '@fontsource/noto-sans-tamil/700.css';
import '@fontsource/noto-sans-devanagari/700.css';

/** One "feel" per brand, with a matching Tamil and Hindi face, so mixed-script lines still look like one design. */
export interface Face { family: string; weight: number; tight: number; line: number; stretch?: string }
export const FONTS: Record<string, Face> = {
  // Anek is drawn narrow and extra bold in Tamil and Hindi, so it stands next to Anton as an equal.
  poster: { family: "'Anton','Anek Tamil Variable','Anek Devanagari Variable'", weight: 800, tight: 0.005, line: 1.16, stretch: 'condensed' },
  modern: { family: "'Poppins','Mukta Malar'", weight: 800, tight: -0.02, line: 1.2 },
  elegant: { family: "'Playfair Display','Noto Serif Tamil','Noto Serif Devanagari'", weight: 800, tight: -0.01, line: 1.22 },
  friendly: { family: "'Baloo 2','Baloo Thambi 2'", weight: 800, tight: -0.01, line: 1.14 },
  classic: { family: "'Lora','Noto Serif Tamil','Noto Serif Devanagari'", weight: 700, tight: -0.01, line: 1.24 },
  hand: { family: "'Caveat Brush','Kavivanar','Kalam'", weight: 700, tight: 0, line: 1.2 },
};
export const PLAIN = "'Poppins','Noto Sans Tamil','Noto Sans Devanagari',sans-serif";
/** The elegant second voice, for one word next to bold letters. */
export const ACCENT = "'Instrument Serif','Noto Serif Tamil','Noto Serif Devanagari','Noto Color Emoji',serif";
export const fontOf = (k: string): Face => {
  const f = FONTS[k] ?? FONTS.modern;
  return { ...f, family: `${f.family},'Noto Sans Tamil','Noto Sans Devanagari','Noto Color Emoji',sans-serif` };
};

const wait = delayRender('fonts');
const SAMPLE = 'Aa₹0 அஆகு अआक';
Promise.all([document.fonts.load(`italic 400 40px ${ACCENT}`, SAMPLE), document.fonts.load(`800 40px ${ACCENT}`, SAMPLE), ...Object.values(FONTS).flatMap((f) => f.family.split(',').map((n) => document.fonts.load(`${f.stretch ?? ''} ${f.weight} 40px ${n}`, SAMPLE))), document.fonts.load(`600 40px ${PLAIN}`, SAMPLE), document.fonts.load(`700 40px ${PLAIN}`, SAMPLE)])
  .then(() => continueRender(wait), () => continueRender(wait));

let ctx: CanvasRenderingContext2D | null = null;
export function widthOf(text: string, size: number, font: string, weight: number, stretch = '') {
  ctx ??= document.createElement('canvas').getContext('2d')!;
  ctx.font = `${stretch} ${weight} ${size}px ${font}`;
  return ctx.measureText(text).width;
}
/** Break words into lines that fit, shrinking the size until they do. */
export function layout(words: string[], font: Face, max: number, start: number, lines: number, min = 38) {
  for (let size = start; ; size -= 4) {
    const space = widthOf(' ', size, font.family, font.weight, font.stretch) + size * 0.1;
    const rows: number[][] = [[]];
    let x = 0;
    let tooWide = false;
    words.forEach((w, i) => {
      const ww = widthOf(w, size, font.family, font.weight, font.stretch) + size * 0.16;
      if (ww > max) tooWide = true;
      if (x + ww > max && rows.at(-1)!.length) { rows.push([]); x = 0; }
      rows.at(-1)!.push(i);
      x += ww + space;
    });
    if ((rows.length <= lines && !tooWide) || size <= min) {
      if (rows.length === 2) { // even out two lines, so that one word is never left alone below a long row
        const ws = words.map((w) => widthOf(w, size, font.family, font.weight, font.stretch) + space);
        const long = (cut: number) => Math.max(ws.slice(0, cut).reduce((a, b) => a + b, 0), ws.slice(cut).reduce((a, b) => a + b, 0));
        let cut = rows[0].length;
        for (let c = 1; c < words.length; c++) if (long(c) < long(cut)) cut = c;
        return { size, rows: [words.map((_, i) => i).slice(0, cut), words.map((_, i) => i).slice(cut)] };
      }
      return { size, rows };
    }
  }
}
