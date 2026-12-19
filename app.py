#!/usr/bin/env python3
"""Niva localhost-first: classic login form + real Google/Facebook OAuth.

Zero dependencies (Python 3.10+ standard library only).
Run:  python app.py   ->  http://127.0.0.1:3000
"""
import hashlib, hmac, html, json, os, secrets, sqlite3, time
import urllib.parse, urllib.request
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data.db"
PORT = int(os.environ.get("PORT", "3000"))

def load_env():
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
load_env()

OAUTH = {
    "google": {
        "auth": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "userinfo": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid email profile",
        "id_env": "GOOGLE_CLIENT_ID", "secret_env": "GOOGLE_CLIENT_SECRET",
        # classic account chooser + confirmation screen, every time
        "extra": {"prompt": "select_account consent", "access_type": "online"},
    },
    "facebook": {
        "auth": "https://www.facebook.com/v19.0/dialog/oauth",
        "token": "https://graph.facebook.com/v19.0/oauth/access_token",
        "userinfo": "https://graph.facebook.com/me?fields=id,name,email",
        "scope": "email,public_profile",
        "id_env": "FACEBOOK_CLIENT_ID", "secret_env": "FACEBOOK_CLIENT_SECRET",
        "extra": {"auth_type": "rerequest"},
    },
}
_states = {}

def db():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, email TEXT, name TEXT,
        provider TEXT NOT NULL DEFAULT 'email', provider_id TEXT,
        password_hash TEXT, created_at INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS sessions(
        token TEXT PRIMARY KEY, user_id INTEGER, expires INTEGER)""")
    return c

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${dk.hex()}"

def check_pw(pw, stored):
    if not stored: return False
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_pw(pw, salt), stored)

def make_session(c, uid):
    tok = secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions VALUES(?,?,?)", (tok, uid, int(time.time()) + 7*86400))
    c.commit(); return tok

CSS = """*{box-sizing:border-box}body{margin:0;font-family:'DM Sans',system-ui,sans-serif;
background:#101418;color:#f3ead9;display:grid;place-items:center;min-height:100vh;padding:20px}
.card{width:min(420px,100%);background:#171d24;border:1px solid #2a333f;border-radius:16px;padding:28px}
h1{margin:0 0 4px;font-size:34px}h1 span{color:#e8b34b}.note{color:#a9b2bd;margin:0 0 20px}
label{display:block;margin:14px 0 6px;font-weight:600}
input{width:100%;padding:12px;border-radius:10px;border:1px solid #39434f;background:#0f1419;color:#fff}
button,a.btn{display:block;width:100%;padding:12px;margin-top:12px;border-radius:10px;border:1px solid #39434f;
background:#1d252f;color:#f3ead9;font-weight:700;text-align:center;text-decoration:none;cursor:pointer}
.primary{background:#e8b34b;color:#171207;border-color:#e8b34b}
.or{display:flex;align-items:center;gap:12px;color:#8b96a3;margin:18px 0 4px}
.or:before,.or:after{content:'';flex:1;height:1px;background:#2a333f}
.err{background:#3a1d1d;border:1px solid #7a3535;padding:10px;border-radius:10px}
.ok{background:#1d3325;border:1px solid #35684a;padding:10px;border-radius:10px}
.small{font-size:13px;color:#a9b2bd}"""

def page(title, body):
    return f"<!doctype html><html lang=en><head><meta charset=utf-8>" \
           f"<meta name=viewport content='width=device-width,initial-scale=1'>" \
           f"<title>{html.escape(title)} · Niva</title><style>{CSS}</style></head>" \
           f"<body><main class=card>{body}</main></body></html>"

def login_page(err="", mode="login"):
    signup = mode == "signup"
    name_field = "<label for=name>Name</label><input id=name name=name autocomplete=name placeholder='Your name' required>" if signup else ""
    body = f"""<h1>Niva<span>.</span></h1>
<p class=note>Your documents stay private to your account.</p>
{('<p class=err>'+html.escape(err)+'</p>') if err else ''}
<form method=post action={'/signup' if signup else '/login'}>
{name_field}
<label for=email>Email</label>
<input id=email name=email type=email autocomplete=email placeholder="you@example.com" required>
<label for=password>Password</label>
<input id=password name=password type=password autocomplete={'new-password' if signup else 'current-password'}
 placeholder="{'At least 8 characters' if signup else 'Your password'}" required>
<button class=primary type=submit>{'Create account' if signup else 'Login'}</button>
</form>
<a class=btn href={'/login' if signup else '/signup'}>{'Already have an account? Login' if signup else 'New here? Create account'}</a>
<div class=or>or</div>
<a class=btn href=/auth/google/start>Continue with Google</a>
<a class=btn href=/auth/facebook/start>Continue with Facebook</a>
<form method=post action=/guest><button type=submit>Continue as guest</button></form>
<form method=post action=/demo><button type=submit>Try Demo — saves nothing</button></form>"""
    return page("Create account" if signup else "Login", body)

def dashboard(user):
    body = f"""<h1>Niva<span>.</span></h1>
<p class=ok>Logged in as <b>{html.escape(user['name'] or user['email'] or 'Guest')}</b></p>
<p class=small>Email: {html.escape(user['email'] or '—')}<br>
Login method: {html.escape(user['provider'])}</p>
<p class=note>Localhost login is working. Next step: attach the document app here.</p>
<form method=post action=/logout><button type=submit>Logout</button></form>"""
    return page("Dashboard", body)

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_html(self, text, code=200, headers=None):
        b = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def redirect(self, to, headers=None):
        self.send_response(302); self.send_header("Location", to)
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers()
    def form(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n).decode()
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
    def current_user(self):
        ck = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        if "niva_session" not in ck: return None
        c = db()
        row = c.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token=? AND s.expires>?""",
            (ck["niva_session"].value, int(time.time()))).fetchone()
        c.close(); return row
    def login_as(self, uid):
        c = db(); tok = make_session(c, uid); c.close()
        self.redirect("/app", {"Set-Cookie":
            f"niva_session={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800"})

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path in ("/", "/login"): return self.send_html(login_page(q.get("error", "")))
        if u.path == "/signup": return self.send_html(login_page(q.get("error", ""), "signup"))
        if u.path == "/app":
            user = self.current_user()
            return self.send_html(dashboard(user)) if user else self.redirect("/login")
        if u.path == "/health":
            return self.send_html(json.dumps({"ok": True, "app": "niva-localhost"}))
        parts = u.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "auth" and parts[2] == "start":
            return self.oauth_start(parts[1])
        if len(parts) == 3 and parts[0] == "auth" and parts[2] == "callback":
            return self.oauth_callback(parts[1], q)
        return self.send_html(page("404", "<h1>404</h1><p class=note>Page not found.</p>"), 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path); f = self.form(); c = db()
        if u.path == "/signup":
            email, pw, name = f.get("email", "").strip().lower(), f.get("password", ""), f.get("name", "").strip()
            if "@" not in email or len(pw) < 8:
                return self.send_html(login_page("Use a valid email and a password of at least 8 characters.", "signup"), 400)
            if c.execute("SELECT 1 FROM users WHERE email=? AND provider='email'", (email,)).fetchone():
                return self.send_html(login_page("Account already exists. Login instead.", "signup"), 409)
            uid = c.execute("INSERT INTO users(email,name,provider,password_hash,created_at) VALUES(?,?,'email',?,?)",
                            (email, name or email.split("@")[0], hash_pw(pw), int(time.time()))).lastrowid
            c.commit(); c.close(); return self.login_as(uid)
        if u.path == "/login":
            email, pw = f.get("email", "").strip().lower(), f.get("password", "")
            user = c.execute("SELECT * FROM users WHERE email=? AND provider='email'", (email,)).fetchone()
            c.close()
            if not user or not check_pw(pw, user["password_hash"]):
                return self.send_html(login_page("Email or password is wrong."), 401)
            return self.login_as(user["id"])
        if u.path in ("/guest", "/demo"):
            kind = u.path[1:]
            uid = c.execute("INSERT INTO users(name,provider,created_at) VALUES(?,?,?)",
                            ("Demo visitor" if kind == "demo" else "Guest", kind, int(time.time()))).lastrowid
            c.commit(); c.close(); return self.login_as(uid)
        if u.path == "/logout":
            ck = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            if "niva_session" in ck:
                c.execute("DELETE FROM sessions WHERE token=?", (ck["niva_session"].value,)); c.commit()
            c.close()
            return self.redirect("/login", {"Set-Cookie": "niva_session=; Path=/; Max-Age=0"})
        return self.send_html(page("404", "<h1>404</h1>"), 404)

    def oauth_start(self, provider):
        cfg = OAUTH.get(provider)
        if not cfg: return self.send_html(page("404", "<h1>Unknown provider</h1>"), 404)
        client_id = os.environ.get(cfg["id_env"], "")
        if not client_id:
            msg = (f"{provider.title()} login is not configured yet. Add {cfg['id_env']} and "
                   f"{cfg['secret_env']} to .env (steps in README). Email, guest and demo work now.")
            return self.send_html(login_page(msg), 503)
        state = secrets.token_urlsafe(24)
        _states[state] = (provider, time.time() + 600)
        params = {"client_id": client_id, "response_type": "code", "scope": cfg["scope"],
                  "state": state,
                  "redirect_uri": f"http://127.0.0.1:{PORT}/auth/{provider}/callback",
                  **cfg["extra"]}
        return self.redirect(cfg["auth"] + "?" + urllib.parse.urlencode(params))

    def oauth_callback(self, provider, q):
        cfg = OAUTH.get(provider)
        saved = _states.pop(q.get("state", ""), None)
        if not cfg or not saved or saved[0] != provider or saved[1] < time.time() or not q.get("code"):
            return self.send_html(login_page("Login link expired. Try again."), 400)
        redirect_uri = f"http://127.0.0.1:{PORT}/auth/{provider}/callback"
        try:
            data = urllib.parse.urlencode({
                "code": q["code"], "client_id": os.environ[cfg["id_env"]],
                "client_secret": os.environ[cfg["secret_env"]],
                "redirect_uri": redirect_uri, "grant_type": "authorization_code"}).encode()
            with urllib.request.urlopen(urllib.request.Request(cfg["token"], data=data), timeout=30) as r:
                access = json.load(r)["access_token"]
            req = urllib.request.Request(cfg["userinfo"],
                                         headers={"Authorization": f"Bearer {access}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                info = json.load(r)
        except Exception:
            return self.send_html(login_page(f"{provider.title()} login failed. Try again."), 502)
        pid = info.get("sub") or info.get("id")
        if not pid: return self.send_html(login_page("Provider returned no account id."), 502)
        c = db()
        user = c.execute("SELECT * FROM users WHERE provider=? AND provider_id=?",
                         (provider, str(pid))).fetchone()
        if not user:
            uid = c.execute("INSERT INTO users(email,name,provider,provider_id,created_at) VALUES(?,?,?,?,?)",
                            (info.get("email"), info.get("name"), provider, str(pid),
                             int(time.time()))).lastrowid
            c.commit()
        else:
            uid = user["id"]
        c.close(); return self.login_as(uid)

def main():
    db().close()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:
        print(f"Port {PORT} is busy. Close the other app, then run again."); raise SystemExit(1)
    print(f"Niva running at http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    srv.serve_forever()

if __name__ == "__main__":
    main()
