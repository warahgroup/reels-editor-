// Usage: node render.mjs jobs.json
// jobs.json: { concurrency, jobs: [{ props, from, to, scale, out }] }. Frames are inclusive. Output keeps transparency.
// A job with "still": true draws one big title as a see-through PNG instead.
import { openBrowser, renderMedia, renderStill, selectComposition } from '@remotion/renderer';
import { readFileSync } from 'node:fs';
import path from 'node:path';

const { jobs, concurrency } = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const serveUrl = path.join(import.meta.dirname, 'build');
const browserExecutable = process.env.SABHA_CHROME || null;
const browser = await openBrowser('chrome', { browserExecutable, chromiumOptions: { gl: null } });
for (const j of jobs) {
  const composition = await selectComposition({ serveUrl, id: j.still ? 'Title' : 'Reel', inputProps: j.props, puppeteerInstance: browser, browserExecutable });
  if (j.still) {
    await renderStill({ composition, serveUrl, inputProps: j.props, puppeteerInstance: browser, browserExecutable, output: j.out, imageFormat: 'png', scale: j.scale ?? 1, logLevel: 'error', overwrite: true });
    continue;
  }
  await renderMedia({
    composition, serveUrl, inputProps: j.props, puppeteerInstance: browser, browserExecutable, outputLocation: j.out,
    codec: 'prores', proResProfile: '4444', pixelFormat: 'yuva444p10le', imageFormat: 'png', muted: true, scale: j.scale ?? 1,
    frameRange: [j.from, Math.min(j.to, composition.durationInFrames - 1)], concurrency: concurrency ?? null, logLevel: 'error', overwrite: true,
  });
}
await browser.close({ silent: true });
