# Niva — localhost first

Niva login build that runs on your own machine first. Classic email/password
login with create-account, Google, Facebook, guest mode, and Try Demo.

Zero dependencies: Python 3.10+ standard library only. No pip install,
no Docker, no database server — users and sessions live in a local SQLite
file (`data.db`, created on first run).

## Setup (localhost)

```bash
git clone https://github.com/dockerprose/niva-localhost.git
cd niva-localhost
python app.py
```

Windows: double-click `run.bat` · Mac/Linux: `./run.sh`

Then open **http://127.0.0.1:3000**

Signup, login, guest, and demo work immediately. Press `Ctrl+C` to stop.
To use another port: `PORT=3001 python app.py` (Google/Facebook redirect
URIs below must then use that same port).

## What works

- **Create account / login** — classic email + password form
- **Continue as guest** — full entry without an account
- **Try Demo** — sample entry, saves nothing
- **Continue with Google** — classic account chooser + confirmation screen
  (needs the one-time setup below)
- **Continue with Facebook** — same idea (setup below)
- Health check: http://127.0.0.1:3000/health

If Google/Facebook keys are not set, those buttons show a clear
"not configured" message instead of a fake login. Email, guest, and demo
keep working.

## Google login setup (one time)

1. Go to https://console.cloud.google.com and create/select a project.
2. APIs & Services → OAuth consent screen → External → app name `Niva`,
   your email → save. Add your own Google account under **Test users**.
3. APIs & Services → Credentials → Create credentials → OAuth client ID →
   **Web application**.
4. Authorized redirect URI (exact):
   `http://127.0.0.1:3000/auth/google/callback`
5. Copy `.env.example` to `.env` and paste your Client ID and Client secret:

   ```
   GOOGLE_CLIENT_ID=your-client-id
   GOOGLE_CLIENT_SECRET=your-client-secret
   ```

6. Restart `python app.py`, click **Continue with Google** — Google shows
   its classic account chooser + confirmation screen, then returns to Niva.

Note: Google allows plain HTTP only on localhost. A public IP or domain
needs HTTPS.

## Facebook login setup (one time)

1. Go to https://developers.facebook.com → create an app → add
   **Facebook Login**.
2. Valid OAuth redirect URI:
   `http://127.0.0.1:3000/auth/facebook/callback`
3. Fill the two values in `.env`:

   ```
   FACEBOOK_CLIENT_ID=your-app-id
   FACEBOOK_CLIENT_SECRET=your-app-secret
   ```

4. Restart `python app.py` and click **Continue with Facebook**.

Facebook usually requires HTTPS except on localhost.

## Environment variables

| Variable | Needed for |
|---|---|
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google login |
| `FACEBOOK_CLIENT_ID` / `FACEBOOK_CLIENT_SECRET` | Facebook login |
| `PORT` | Optional, default `3000` |

`.env` is gitignored — never commit real secrets.

## Tests

```bash
python -m unittest discover -s tests -v
```

## Project structure

```
niva-localhost/
├── app.py          # whole app: server, auth, OAuth, SQLite
├── run.bat         # Windows launcher
├── run.sh          # Mac/Linux launcher
├── .env.example    # copy to .env, add OAuth keys
└── tests/          # unit tests
```

## Troubleshooting

- **"Port 3000 is busy"** — another app is using it. Close that app, or run
  `PORT=3001 python app.py` and open http://127.0.0.1:3001
- **Google button says not configured** — `.env` is missing or the two
  `GOOGLE_*` values are empty. Fill them and restart.
- **Google redirect error** — the redirect URI in Google Console must match
  exactly: `http://127.0.0.1:3000/auth/google/callback`
- **Reset all users** — stop the app and delete `data.db`, then run again.

## Security notes

- Passwords: PBKDF2-HMAC-SHA256, per-user salt, 200k iterations.
- Sessions: random token, HttpOnly cookie, 7-day expiry, server-side
  revoke on logout.
- OAuth: `state` parameter checked; Google uses
  `prompt=select_account consent` for the classic confirmation screen.
- `.env` and `data.db` are gitignored — never commit secrets or user data.

## Module 1 — every login type

| Login | Status | Notes |
|---|---|---|
| Email + password | Works | Signup, login, wrong-password and duplicate-email errors |
| Create account | Works | Name, email, password (8+), auto sign-in |
| Keep me signed in | Works | Checked = 30-day cookie; unchecked = browser-session cookie |
| Show password | Works | Show/Hide toggle on the password field |
| Forgot password | Works | Reset link valid 30 min, single-use, old sessions revoked. Localhost: link printed in the server terminal; set `SMTP_*` in `.env` to email it |
| Continue as guest | Works | Guest account + session |
| Try Demo | Works | Saves nothing — no user row, no session row, stateless cookie |
| Google | Needs your keys | Classic account chooser + confirmation (`prompt=select_account consent`, PKCE). Add `GOOGLE_CLIENT_ID/SECRET` to `.env` |
| Facebook | Needs your keys | Add `FACEBOOK_CLIENT_ID/SECRET` to `.env` |

Check readiness any time: `http://127.0.0.1:3000/auth/status`
The server also prints Google/Facebook readiness on startup.
