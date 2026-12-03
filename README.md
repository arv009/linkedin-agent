# LinkedIn Agent

A LinkedIn-only clone of the Social Media Agent, made for a team. Everyone signs in with their own account
and gets their own workspace: their own data, ML model, drafts and connected accounts.

## Run it

```bash
cd "Marketing App/LinkedIn Agent"
cp .env.example .env        # fill in what you have (all optional to start)
.venv/bin/python -m streamlit run app/streamlit_app.py
```

`.venv` points to the Social Media Agent's Python environment (same packages). On another machine:
`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.

The first account you create becomes the **admin**.

## Sign-in and team

- Passwords are stored as salted scrypt hashes in `data/app.db`.
- Sign-up is open by default. Set `SIGNUP_CODE` so only people with the code can join, or add people on
  **Team** (admins only), where you can also change roles, reset passwords and turn accounts off.
- Each person only sees their own drafts, data and connections (every query filters on their user id).
- Refreshing the browser signs you out (Streamlit keeps sign-in per browser tab).

## Tabs

| Tab | What it does |
|---|---|
| **Dashboard** | Posts, impressions, interactions and engagement rate (last 30 days vs the 30 before), weekly trend, format comparison, best day/hour heatmap, follower growth, queue status, top posts. Sample data until you upload your own. |
| **Review Queue** | Drafts from the AI or written by you. Edit the caption, create/adjust the on-brand graphic (or carousel), polish it in Canva and bring it back, approve, then schedule to LinkedIn through Buffer (a time you choose or the next queue slot). Reject with a note the AI reads. |
| **AI Marketing** | Chat with the LinkedIn agent (Claude). Quick actions: write a post, carousel, post ideas, weekly plan, "what works?". It reads your insights, scores 3 variants with your model, picks the best time and puts the winner in the Review Queue. It can read your Google Drive docs. It can't approve or post. |
| **Data & ML** | Upload LinkedIn analytics exports (.xlsx, imported automatically, including followers and audience) or any CSV/Excel of posts (you match the columns). Import from Google Drive or pull from Buffer. Browse/download/delete your data, charts and correlations, then train and compare models (linear, random forest, gradient boosting), see feature importance, and predict a post's engagement and best times. |
| **Brand Kit** | Each person's own brand: name, tagline, voice, audience, colors (or picked automatically from their logo and designs), headline and body fonts (.ttf/.otf), logos for dark and light backgrounds, an optional background template, up to 8 sample designs and a brand guidelines file (PDF, Word, text). Every graphic uses it, and the AI writes in that voice and follows the guidelines. "Analyse my brand" lets Claude read the samples and guidelines and suggest the kit. |
| **Connections** | Each person connects **Buffer** (API key), **Canva** and **Google Drive** (sign-in buttons). Stored encrypted. |

Until someone has 30 real posts, the model also uses the bundled LinkedIn sample data, and the AI is told so.

## Admin setup (app-wide, in `.env` or Streamlit Secrets)

| Setting | Why |
|---|---|
| `APP_SECRET_KEY` | Encrypts everyone's saved connections. Keep it the same forever (without it, a key is created in `data/.secret_key`). |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | Powers AI Marketing. Default model is Haiku 5.5 (as in the Social Media Agent); it steps up to Sonnet/Opus if a request is declined. |
| `CLOUDINARY_URL` | Public image links for Buffer. Text-only posts work without it. For carousels (sent as PDF) turn on *Allow delivery of PDF and ZIP files* in Cloudinary. |
| `CANVA_CLIENT_ID/SECRET` | One Canva integration for the app (canva.com/developers). Redirect URL = the app URL. |
| `GOOGLE_CLIENT_ID/SECRET` | One Google OAuth client (Drive API enabled). Redirect URL = the app URL. |
| `APP_URL`, `APP_TIMEZONE`, `SIGNUP_CODE` | Redirect URL for the Connect buttons, local time for scheduling, optional sign-up code. |

Each teammate then adds their own Buffer key and connects their own Canva and Google Drive.

## Deploying

**Hostinger VPS (recommended):** follow [deploy/DEPLOY.md](deploy/DEPLOY.md). One script (`deploy/setup.sh`)
sets up the app as a service behind Nginx with HTTPS, a firewall and nightly backups. Updates afterwards:
`git push`, then `sudo linkedin-agent-update` on the server.

Avoid Streamlit Community Cloud for team use: its disk resets on restart, which erases `data/` (accounts,
drafts, uploads).

## Layout

```
deploy/                  VPS setup script, service, Nginx config, backup and update scripts, DEPLOY.md
app/streamlit_app.py     sign-in, navigation
app/views/               dashboard, review, ai_marketing, data, connections, account, team
src/linkedin_agent/
  db.py, auth.py, vault.py   database, accounts, encrypted connections
  dataset.py, linkedin_export.py   uploads, column matching, followers, audience
  features.py, model.py, training.py   features, models, per-user training
  agent.py                 the Claude tool-use loop (tools scoped to the signed-in user)
  review_queue.py          drafts, graphics, scheduling
  buffer_api.py, canva.py, drive.py, oauth.py, image_host.py   integrations
  brand.py                 each person's brand kit (colors, fonts, logos, guidelines, AI analysis)
  graphics.py              on-brand images and carousels in each person's brand (brand.json = example kit)
data/sample/linkedin_sample.csv   synthetic LinkedIn posts (example data only)
data/users/<id>/         each person's uploads, model and graphics
```
