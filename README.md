# Reel Sabha

A private web app that turns raw footage, a voiceover, music and two sample reels into three finished 9:16 Instagram ad reels.
Fourteen agents, named after the Mahabharata, do the work in a live office. You say yes four times.

**To put it online, follow [docs/SETUP.md](docs/SETUP.md).**

| Folder | What is in it |
|---|---|
| `app/worker` | The server on Cloudflare Workers: login, uploads (R2), job queue and costs (D1), chat with Krishnan, watch links |
| `app/web` | The screens and the live office (React) |
| `app/shared` | The cast, the steps, the prices and the reels playbook |
| `engine/sabha` | The agents and the renderer (Python) |
| `engine/overlay` | Captions, badges, festival art and the end card (Remotion) |
| `engine/modal_app.py` | Runs the engine on Modal |
| `scripts/deploy.mjs` | What the Deploy button runs |

## Run it on your computer

Needs Node 22, Python 3.12 and ffmpeg.

```
cd app && npm ci && npm run build
printf 'APP_PASSWORD=test-password\nENGINE_SECRET=dev-secret\nENGINE_URL=http://127.0.0.1:8900\n' > .dev.vars
npx wrangler d1 migrations apply reel-sabha --local && npx wrangler dev

cd engine && pip install -r requirements.txt -r requirements-dev.txt
(cd overlay && npm ci && npm run bundle && npm run browser)
python local_server.py
```

`python engine/tests/e2e.py --media DIR` drives a whole job, with your own test files in `DIR`.
`python engine/tests/fake_gemini.py` stands in for Gemini; set `GEMINI_BASE=http://127.0.0.1:8901` for the engine and in `.dev.vars`.

Without a Gemini key the app runs in demo mode: the editing is real and the choices come from fixed rules.

Keep client files and keys out of this repository. Files live in R2, and keys live in GitHub secrets and in the app's Settings.

Remotion is free for individuals and companies of up to 3 people. Larger companies need a [licence](https://www.remotion.dev/license).
