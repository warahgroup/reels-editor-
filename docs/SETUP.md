# Put Reel Sabha online

You do this once. It takes about 20 minutes, and most of that is waiting.
Never send a key in chat. Paste each one only in the place named here.

## 1. Get two accounts ready

**Cloudflare** (the website, your files, the database)
1. Open [dash.cloudflare.com](https://dash.cloudflare.com). Choose **R2** on the left and turn it on. It asks for a card. The first 10 GB are free.
2. Copy your **Account ID**. It is on the Workers page, on the right side.
3. Open [API Tokens](https://dash.cloudflare.com/profile/api-tokens), then **Create Token**. Use the template **Edit Cloudflare Workers**.
4. Before you save it, press **Add more** under Permissions and add **Account, D1, Edit**. Check that **Workers R2 Storage, Edit** is in the list too.
5. Under Zone Resources choose **All zones**. Create the token and copy it. Cloudflare shows it only once.

**Modal** (the video machine, paid by the second)
1. Open [modal.com](https://modal.com) and sign in.
2. Open [Settings, API Tokens](https://modal.com/settings/tokens), then **New Token**. Copy the ID (starts with `ak-`) and the secret (starts with `as-`).

## 2. Paste five values in GitHub

Open [Secrets for this repository](https://github.com/warahgroup/reels-editor-/settings/secrets/actions). Press **New repository secret** for each one. The name must match exactly.

| Name | Value |
|---|---|
| `CLOUDFLARE_API_TOKEN` | the Cloudflare token |
| `CLOUDFLARE_ACCOUNT_ID` | the Account ID |
| `MODAL_TOKEN_ID` | starts with `ak-` |
| `MODAL_TOKEN_SECRET` | starts with `as-` |
| `APP_PASSWORD` | a password you invent, 10 characters or more. You log in to the app with it. |

## 3. Press the button

1. Open [Put Reel Sabha online](https://github.com/warahgroup/reels-editor-/actions/workflows/deploy.yml).
2. Press **Run workflow**, then the green **Run workflow**.
3. Wait 10 to 20 minutes the first time. Later runs are quicker.
4. Open the finished run. The page shows your link. If something is missing, it says what.

## 4. Add the AI keys inside the app

Open your link, log in, and go to **Settings**. Each key is tested when you save it.

| Key | Needed? | Get it at |
|---|---|---|
| Gemini | Yes | [aistudio.google.com/apikey](https://aistudio.google.com/apikey). Turn on billing there, because the free plan does not allow the stronger models. |
| OpenRouter | No. It makes the team's discussions free. | [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) |
| Pexels | No. Stock photos and clips. | [pexels.com/api](https://www.pexels.com/api/) |
| Pixabay | No. Drawings and stickers. | [pixabay.com/api/docs](https://pixabay.com/api/docs/) |

## 5. Make the first reel

1. **Brands**: add the brand. Fill in colours, phone, WhatsApp, place and logo.
2. **New job**: drop in the footage, the voiceover, a song and two sample reels. Write what you want.
3. The team stops 4 times for your yes: sound, ideas, plan, teaser.
4. On your phone, open the link, go to **Settings** and turn on notifications.

Start with a short voiceover of 20 to 30 seconds. It is quick and cheap to check.

## If something goes wrong

| You see | Do this |
|---|---|
| "The video engine is not connected yet" | Run step 3 again. |
| "This Gemini key is on the free plan" | Turn on billing in Google AI Studio, then press Retry on the job. |
| "Reached its cost limit" | Raise the limit on the job page. It carries on from the same place. |
| "Something broke at this step" | Press Retry. Finished steps are not done or paid for again. |

If you replace the Modal token, run step 3 again and paste the AI keys in Settings once more, because the Modal secret is also the lock for them.
