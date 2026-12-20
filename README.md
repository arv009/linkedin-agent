# LinkedIn Agent

**An AI marketing teammate for LinkedIn that learns from your own results, writes posts and graphics in your
brand, and only publishes what you approve.**

Most people and small teams post on LinkedIn by guesswork: they don't know which topics, formats or times
work for their audience, they make graphics by hand, and posting consistently eats hours every week.
LinkedIn Agent brings the whole workflow into one place: data, writing, design, approval and scheduling.

## What it does

1. **Learns what works for you.** Upload your LinkedIn analytics export (or any spreadsheet of posts). The
   app analyses your history and trains a machine-learning model on your own posts to find the topics,
   formats, lengths, days and hours that get you the most engagement.
2. **Writes posts with that knowledge.** Ask the AI (Claude) for a post, a carousel, a week of ideas or a
   content plan. It checks your insights first, writes several versions, scores them with your model and
   keeps the strongest one.
3. **Designs on-brand graphics.** Every person or business sets up a Brand Kit: logo, colors, fonts,
   background template, sample designs and brand guidelines. Graphics and carousels follow that brand
   automatically, and the AI writes in that brand's voice. Polish any graphic in Canva and bring it back.
4. **Waits for your approval.** Everything lands in a Review Queue with a LinkedIn-style preview. Edit,
   ask for a revision, reject with a note the AI learns from, or approve. Nothing is posted without you.
5. **Schedules at the best time.** Approved posts go to LinkedIn through Buffer, at the time your data
   suggests or one you choose.
6. **Shows how you're doing.** A dashboard tracks impressions, engagement rate, follower growth, your best
   posts and your best posting times.

## Who it's for and how it helps

| You are... | What you get |
|---|---|
| **A founder, consultant or professional** building a personal brand | A steady flow of posts in your voice, based on what your audience actually responds to, in minutes instead of hours. |
| **A small business** | On-brand content and graphics without hiring a designer or a full-time social media manager. |
| **A marketing agency or freelancer** | One app for several clients or teammates: everyone signs in to their own workspace with their own brand, data and accounts. |
| **A marketing team** | A shared approval workflow, admin controls for the team, and decisions backed by data instead of opinion. |

**The benefits in short:**

- **Save time.** Writing, designing and scheduling a week of posts takes minutes.
- **Grow faster.** Posts are shaped by your own engagement data and published when your audience is online.
- **Stay on brand.** Every graphic and caption follows your colors, fonts, logo and guidelines.
- **Stay in control.** The AI drafts and suggests; a person always approves before anything goes live.
- **Keep data private.** Each account only sees its own data, drafts and connections. Saved keys are
  encrypted.

## Features

| Area | Highlights |
|---|---|
| **Dashboard** | Posts, impressions, interactions and engagement rate (last 30 days vs the 30 before), weekly trend, format comparison, best day and hour heatmap, follower growth, top posts and a getting-started checklist. |
| **Review Queue** | Live LinkedIn preview, writing tips, graphic and carousel editor (15 built-in layouts: pill cover, statement, big number, myth vs fact, quote, numbered step, point, checklist, numbered list, three stats, four cards, call to action and three photo layouts, plus your own learned layouts), Canva round trip, approve or reject with notes, schedule to Buffer. |
| **AI Marketing** | Chat with the agent. Quick actions: write a post, carousel, post ideas, weekly plan, "what works for me?". Reads your Google Drive docs for context. It can't approve or post on its own. |
| **Data & ML** | Import LinkedIn exports (posts, followers, audience), any CSV or Excel file with column matching, Google Drive or Buffer. Charts and correlations, model comparison (linear, random forest, gradient boosting), feature importance, engagement prediction for a draft and best times to post. |
| **Brand Kit** | Name, tagline, voice, audience, colors (or picked automatically from your logo), heading and body fonts, logos for dark and light backgrounds, background template, a photo library for the photo layouts, up to 20 sample designs and a guidelines file. Uploading designs offers matching colors (light or dark style). **Study my designs** has the AI learn each sample's layout (background, shapes, text positions, fonts, list, button, logo; photos and icons are reused), so new graphics follow your own designs. "Analyse my brand" suggests voice, audience and style. |
| **Connections** | Each person connects their own **Buffer**, **Canva** and **Google Drive**. |
| **Team** | The first account is the admin. Add people, change roles, reset passwords, turn accounts off and gate sign-up with a team code. |

Until someone has 30 real posts, the model fills in with bundled sample data, and the AI says so.

## Built with

Python, Streamlit, Claude (Anthropic API), scikit-learn, pandas, Pillow, SQLite, and the Buffer, Canva
Connect, Google Drive and Cloudinary APIs.

## Run it locally

```bash
git clone https://github.com/arv009/linkedin-agent.git
cd linkedin-agent
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # fill in what you have (everything is optional to start)
.venv/bin/python -m streamlit run app/streamlit_app.py
```

Open http://localhost:8501. The first account you create becomes the **admin**.

## Settings (in `.env` or Streamlit Secrets)

| Setting | Why |
|---|---|
| `APP_SECRET_KEY` | Encrypts everyone's saved connections. Keep it the same forever (without it, a key is created in `data/.secret_key`). |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | Powers AI Marketing and "Analyse my brand". The default model is Haiku 5.5; it steps up to Sonnet or Opus if a request is declined. |
| `CLOUDINARY_URL` | Public image links for Buffer. Text-only posts work without it. For carousels (sent as PDF), turn on *Allow delivery of PDF and ZIP files* in Cloudinary. |
| `CANVA_CLIENT_ID`, `CANVA_CLIENT_SECRET` | One Canva integration for the app (canva.com/developers). Redirect URL = the app URL. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | One Google OAuth client with the Drive API enabled. Redirect URL = the app URL. |
| `BRAND_STUDY_MODEL` | Model that learns layouts from sample designs (default Claude Opus 5.5, about $0.15 per design; set `claude-sonnet-5-5` or `claude-haiku-5-5` to spend less). |
| `APP_URL`, `APP_TIMEZONE`, `SIGNUP_CODE` | Redirect URL for the Connect buttons, local time for scheduling, optional team sign-up code. |

Each teammate then adds their own Buffer key and connects their own Canva and Google Drive.

## Deploying

- **Your own server (recommended for teams):** follow [deploy/DEPLOY.md](deploy/DEPLOY.md). One script
  (`deploy/setup.sh`) sets up the app on an Ubuntu VPS (for example Hostinger) as a service behind Nginx,
  with HTTPS, a firewall and nightly backups. Updates: `git push`, then `sudo linkedin-agent-update`.
- **Streamlit Community Cloud (free, good for demos):** point it at `app/streamlit_app.py` and put the
  settings in Secrets. Its disk resets on every restart, which erases accounts, drafts and uploads.

## Security and privacy

- Passwords are stored as salted scrypt hashes.
- Every query is filtered by the signed-in user, so people only see their own data.
- Buffer, Canva and Google Drive credentials are encrypted at rest.
- Refreshing the browser signs you out (Streamlit keeps sign-in per browser tab).

## Project layout

```
app/streamlit_app.py     sign-in and navigation
app/views/               dashboard, review, ai_marketing, data, brand_kit, connections, account, team
app/ui.py                shared design system (cards, KPIs, LinkedIn preview)
src/linkedin_agent/
  db.py, auth.py, vault.py              database, accounts, encrypted connections
  dataset.py, linkedin_export.py        uploads, column matching, followers, audience
  features.py, model.py, training.py    features, models, per-user training
  agent.py                              the Claude tool-use loop (scoped to the signed-in user)
  review_queue.py                       drafts, graphics, scheduling
  brand.py, graphics.py                 each person's Brand Kit and the graphics made from it
  templates.py                          layouts learned from each person's sample designs
  buffer_api.py, canva.py, drive.py, oauth.py, image_host.py   integrations
deploy/                  VPS setup script, service, Nginx config, backup and update scripts
data/sample/             synthetic LinkedIn posts (example data only)
```
