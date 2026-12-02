# Deploying LinkedIn Agent on a Hostinger VPS

About 20 minutes. You need a Hostinger **VPS** (KVM 1 or 2 works; regular web hosting can't run this app),
a domain, and your keys (Claude, and optionally Cloudinary, Canva, Google).

## 1. Create the VPS

hPanel → **VPS** → choose the plan → operating system **Ubuntu 24.04** (plain OS, no control panel).
Set a strong root password (or add your SSH key). Note the server's **IP address**.

If hPanel shows a VPS **firewall**, allow ports **22, 80 and 443**.

## 2. Point your domain at it

hPanel → **Domains → DNS / Nameservers** for your domain → add a record:

| Type | Name | Points to | TTL |
|---|---|---|---|
| A | `app` | your VPS IP | 300 |

That makes the app `app.yourdomain.com` (use `@` instead of `app` for the bare domain). DNS can take a few
minutes up to an hour. Check from your Mac: `dig +short app.yourdomain.com` should print the VPS IP.

## 3. Run the setup script

From your Mac's Terminal:

```bash
ssh root@YOUR_VPS_IP
```

Then on the server (replace the domain and email; the email is for HTTPS certificate notices):

```bash
curl -fsSL https://raw.githubusercontent.com/arv009/linkedin-agent/main/deploy/setup.sh -o setup.sh && sudo bash setup.sh app.yourdomain.com you@email.com
```

It installs everything, starts the app, sets up HTTPS, the firewall and daily backups, and at the end prints
the **team sign-up code**. If DNS wasn't ready yet, it says so: run the same command again later (it's safe
to rerun).

## 4. Add your keys

```bash
sudo nano /etc/linkedin-agent.env
```

Fill in `ANTHROPIC_API_KEY`, and when you have them `CLOUDINARY_URL`, `CANVA_CLIENT_ID/SECRET`,
`GOOGLE_CLIENT_ID/SECRET`. Save (Ctrl-O, Enter, Ctrl-X), then:

```bash
sudo systemctl restart linkedin-agent
```

**Copy `APP_SECRET_KEY` from that file to your password manager.** It encrypts everyone's saved Buffer,
Canva and Google connections; if it's lost or changed, everyone has to reconnect.

## 5. First sign-in

Open `https://app.yourdomain.com` and create **your** account first: the first account is the admin.
Then share the link and the sign-up code with your team (you can see or change the code in the settings file;
restart after changing it).

## 6. Canva and Google redirect URLs

In the Canva developer portal and in Google Cloud Console (OAuth client), set the redirect URL to
`https://app.yourdomain.com/` (with the trailing slash). In Google, also add `https://app.yourdomain.com` under
Authorized JavaScript origins. While your Google app is in *Testing* mode, add each teammate's Google email as
a test user.

## Everyday commands (on the server)

| What | Command |
|---|---|
| Put new code from GitHub live (backs up first) | `sudo linkedin-agent-update` |
| See the app's logs | `sudo journalctl -u linkedin-agent -f` |
| Restart the app | `sudo systemctl restart linkedin-agent` |
| Backup now | `sudo linkedin-agent-backup` |
| List backups | `ls -lh /var/backups/linkedin-agent` |

Your workflow: change code on your Mac → test locally → `git push` → on the server `sudo linkedin-agent-update`.

Backups run every night at 02:30 and are kept for 14 days on the server. Also turn on Hostinger's VPS
**weekly backups / snapshots** in hPanel, so there's a copy outside the server too.

## Where things live on the server

| Path | What |
|---|---|
| `/opt/linkedin-agent/app` | the code (from GitHub) |
| `/opt/linkedin-agent/venv` | Python packages |
| `/var/lib/linkedin-agent` | **all data**: accounts, drafts, uploads, models, graphics |
| `/etc/linkedin-agent.env` | settings and keys (readable by root and the app only) |
| `/var/backups/linkedin-agent` | nightly backups |

## Troubleshooting

- **"Connecting…" forever or a 502 error:** check `sudo journalctl -u linkedin-agent -n 50` for a Python error.
- **HTTPS failed:** DNS isn't pointing at the server yet, or ports 80/443 are blocked in the hPanel firewall.
  Fix that and rerun the setup command.
- **Upload fails for big files:** the limit is 50 MB (in `deploy/nginx.conf` and the service file).
- **Private repo:** if you make the GitHub repo private, the server can't download it anonymously, and the
  `curl` in step 3 also needs the repo public (or copy `setup.sh` over with `scp`). Run setup once (it stops at
  "Couldn't clone"), then give the server a read-only deploy key:
  1. `sudo -u linkedin mkdir -p /opt/linkedin-agent/.ssh && sudo -u linkedin ssh-keygen -t ed25519 -N "" -f /opt/linkedin-agent/.ssh/id_ed25519`
  2. `sudo cat /opt/linkedin-agent/.ssh/id_ed25519.pub` → paste it in GitHub → repo **Settings → Deploy keys → Add**.
  3. `sudo -u linkedin ssh -o StrictHostKeyChecking=accept-new -T git@github.com` (says "successfully authenticated").
  4. Rerun setup with the SSH address: `sudo REPO=git@github.com:arv009/linkedin-agent.git bash setup.sh app.yourdomain.com you@email.com`
