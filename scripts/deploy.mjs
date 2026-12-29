// Puts Reel Sabha online. Safe to run again at any time: it only updates what is already there.
// Needs: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, MODAL_TOKEN_ID, MODAL_TOKEN_SECRET, APP_PASSWORD.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');
const app = path.join(root, 'app'), engine = path.join(root, 'engine');
const env = process.env;
const summary = (t) => { console.log('\n' + t); if (env.GITHUB_STEP_SUMMARY) appendFileSync(env.GITHUB_STEP_SUMMARY, t + '\n\n'); };
const stop = (t) => { summary('**Stopped.** ' + t); process.exit(1); };

function run(cmd, args, { cwd = app, quiet = false, may = false, extra = {} } = {}) {
  const r = spawnSync(cmd, args, { cwd, encoding: 'utf8', env: { ...env, CI: '1', WRANGLER_SEND_METRICS: 'false', ...extra }, maxBuffer: 1 << 28, stdio: ['ignore', 'pipe', 'pipe'] });
  const out = (r.stdout ?? '') + (r.stderr ?? '');
  if (!quiet) process.stdout.write(out);
  if (r.status !== 0 && !may) { if (quiet) process.stdout.write(out); return { ok: false, out, stdout: r.stdout ?? '' }; }
  return { ok: r.status === 0, out, stdout: r.stdout ?? '' };
}
const wrangler = (args, o) => run('npx', ['wrangler', ...args], o);

// 1. Is everything there?
const NEED = { CLOUDFLARE_API_TOKEN: 'Cloudflare token', CLOUDFLARE_ACCOUNT_ID: 'Cloudflare account ID', MODAL_TOKEN_ID: 'Modal token ID', MODAL_TOKEN_SECRET: 'Modal token secret', APP_PASSWORD: 'password you choose for the app' };
for (const k of Object.keys(NEED)) env[k] = (env[k] ?? '').trim();
const missing = Object.keys(NEED).filter((k) => !env[k]);
if (missing.length) stop(`These GitHub secrets are missing: ${missing.map((k) => `\`${k}\` (${NEED[k]})`).join(', ')}. Add them under Settings, Secrets and variables, Actions. docs/SETUP.md shows each step.`);
if (env.APP_PASSWORD.length < 10) stop('`APP_PASSWORD` is too short. Use at least 10 characters, because anyone with the link can try to guess it.');
if (!env.MODAL_TOKEN_ID.startsWith('ak-') || !env.MODAL_TOKEN_SECRET.startsWith('as-')) stop('The Modal values look wrong. `MODAL_TOKEN_ID` starts with `ak-` and `MODAL_TOKEN_SECRET` starts with `as-`.');

// The app and the engine share this. It is also the lock for the API keys saved in Settings.
const secret = createHash('sha256').update(`reel-sabha:${env.MODAL_TOKEN_SECRET}`).digest('hex');
if (env.GITHUB_ACTIONS) console.log(`::add-mask::${secret}`);

// 2. Cloudflare first, because it fails fast when something is not set up.
const dbs = wrangler(['d1', 'list', '--json'], { quiet: true });
if (!dbs.ok) stop('Cloudflare refused the token. Check `CLOUDFLARE_ACCOUNT_ID`, and that the token has D1 Edit, Workers R2 Storage Edit and Workers Scripts Edit.');
const list = () => JSON.parse(wrangler(['d1', 'list', '--json'], { quiet: true }).stdout.replace(/^[^[]*/, ''));
let db = list().find((d) => d.name === 'reel-sabha');
if (!db) { if (!wrangler(['d1', 'create', 'reel-sabha', '--location', 'apac']).ok) stop('The database could not be made. Check that the Cloudflare token has D1 Edit.'); db = list().find((d) => d.name === 'reel-sabha'); }
if (!db) stop('The database was made but cannot be found yet. Run this again in a minute.');

const bucket = wrangler(['r2', 'bucket', 'create', 'reel-sabha'], { quiet: true, may: true });
if (!bucket.ok && !/already (exists|own)|10004/i.test(bucket.out)) { console.log(bucket.out); stop('File storage could not be made. Open Cloudflare, choose R2, and turn it on once (it asks for a card, and the first 10 GB are free). Also check that the token has Workers R2 Storage Edit.'); }
// Raw footage moves to cheaper storage after 30 days. It stays usable.
const rule = wrangler(['r2', 'bucket', 'lifecycle', 'add', 'reel-sabha', 'raw-to-cheaper', 'raw/', '--ia-transition-days', '30', '--force'], { quiet: true, may: true });
if (!rule.ok && !/already|exist|duplicate/i.test(rule.out)) console.log('The cheaper-storage rule was not added. Everything still works.');

// 3. The video engine.
console.log('\nBuilding the video engine. The first time takes 10 to 20 minutes.');
if (!run('modal', ['secret', 'create', 'reels-engine', `ENGINE_SECRET=${secret}`, '--force'], { cwd: engine, quiet: true }).ok) stop('Modal refused the token. Make a new one at modal.com/settings/tokens and replace both Modal secrets.');
if (!run('modal', ['deploy', 'modal_app.py'], { cwd: engine }).ok) stop('The video engine did not build. The log above has the reason.');
const url = run('python3', ['-c', "import modal; print('URL=' + modal.Function.from_name('reel-sabha-engine', 'start').get_web_url())"], { cwd: engine, quiet: true }).stdout.match(/URL=(https:\S+)/)?.[1];
if (!url) stop('The engine was built but its web address could not be read. Run this again.');

// 4. The app.
const cfg = JSON.parse(readFileSync(path.join(app, 'wrangler.jsonc'), 'utf8').replace(/^\s*\/\/.*$/gm, ''));
cfg.d1_databases[0].database_id = db.uuid;
cfg.vars = { ENGINE_URL: url };
writeFileSync(path.join(app, 'wrangler.deploy.jsonc'), JSON.stringify(cfg, null, 2));
const C = ['-c', 'wrangler.deploy.jsonc'];
if (!run('npm', ['run', 'build']).ok) stop('The app did not build. The log above has the reason.');
if (!wrangler(['d1', 'migrations', 'apply', 'reel-sabha', '--remote', ...C]).ok) stop('The database could not be updated.');
const dir = mkdtempSync(path.join(tmpdir(), 'rs-'));
const file = path.join(dir, 'secrets.json');
writeFileSync(file, JSON.stringify({ APP_PASSWORD: env.APP_PASSWORD, ENGINE_SECRET: secret }), { mode: 0o600 });
const dep = wrangler(['deploy', ...C, '--secrets-file', file]);
rmSync(dir, { recursive: true, force: true });
if (!dep.ok) stop('The app could not be put online. If the log mentions a workers.dev subdomain, open Workers in Cloudflare once and choose a name.');
const site = dep.out.match(/https:\/\/[a-z0-9.-]+\.workers\.dev/i)?.[0];

// 5. Does it answer?
if (site) {
  let ok = false;
  for (let i = 0; i < (Number(env.WAIT_TRIES) || 10) && !ok; i++) {
    try { ok = (await fetch(site + '/api/me')).status === 401; } catch { /* not up yet */ }
    if (!ok) await new Promise((r) => setTimeout(r, 5000));
  }
  let eng = false;
  try { eng = (await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', 'x-engine-secret': 'wrong' }, body: '{}' })).status === 401; } catch { /* reported below */ }
  summary(`### Reel Sabha is online\n\nOpen **${site}** and log in with your \`APP_PASSWORD\`. Then go to Settings and paste the Gemini key.\n\n${ok ? 'The app answers.' : 'The app did not answer yet. Give it a few minutes.'} ${eng ? 'The video engine answers.' : 'The video engine did not answer the test call.'}`);
} else summary('### Reel Sabha is online\n\nOpen the address shown under Workers in Cloudflare.');
