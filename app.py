#!/usr/bin/env python3
"""Niva localhost-first: classic login form + real Google/Facebook OAuth.

Zero dependencies (Python 3.10+ standard library only).
Run:  python app.py   ->  http://127.0.0.1:3000
"""
import hashlib, hmac, html, json, os, secrets, sqlite3, time
import smtplib, urllib.parse, urllib.request
from email.message import EmailMessage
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
    c.execute("""CREATE TABLE IF NOT EXISTS password_resets(
        token_hash TEXT PRIMARY KEY, user_id INTEGER, expires INTEGER, used INTEGER DEFAULT 0)""")
    return c

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}${dk.hex()}"

def check_pw(pw, stored):
    if not stored: return False
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_pw(pw, salt), stored)

def make_session(c, uid, keep=True):
    tok = secrets.token_urlsafe(32)
    ttl = 30*86400 if keep else 12*3600
    c.execute("INSERT INTO sessions VALUES(?,?,?)", (tok, uid, int(time.time()) + ttl))
    c.commit(); return tok

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:'DM Sans',system-ui,-apple-system,sans-serif;color:#14201a;background:#fff}
.split{display:grid;grid-template-columns:1fr 1fr;min-height:100vh}
.left{display:flex;flex-direction:column;padding:34px 48px}
.logo{font-weight:800;font-size:20px}.logo i{display:inline-grid;place-items:center;width:30px;height:30px;
background:#14632f;color:#fff;border-radius:8px;font-style:normal;margin-right:8px}
.logo span{color:#e8b34b}
.form{width:min(420px,100%);margin:auto;padding:36px 0}
h1{font-size:40px;letter-spacing:-.02em;margin:0 0 8px}
.sub{color:#5c6a61;margin:0 0 28px;line-height:1.5}
.social{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.social a,.ghost{display:block;text-align:center;padding:13px;border:1px solid #d8ded9;border-radius:12px;
color:#14201a;text-decoration:none;font-weight:600;background:#fff;cursor:pointer;width:100%;font-size:15px}
.social a:hover,.ghost:hover{border-color:#14632f}
.or{display:flex;align-items:center;gap:14px;color:#7a877e;font-size:13px;margin:22px 0 4px}
.or:before,.or:after{content:'';flex:1;height:1px;background:#e2e7e3}
label{display:block;margin:16px 0 7px;font-weight:600;font-size:14px}
.pwrow{display:flex;justify-content:space-between;align-items:baseline}
.pwrow a{color:#14632f;font-size:13px;font-weight:600;text-decoration:none}
input[type=email],input[type=password],input[type=text]{width:100%;padding:13px 14px;border:1px solid #cfd8d1;
border-radius:12px;font-size:15px;background:#fff;color:#14201a}
input:focus{outline:2px solid #14632f33;border-color:#14632f}
.keep{display:flex;gap:9px;align-items:center;margin:16px 0;font-size:14px;color:#33413a}
.keep input{accent-color:#14632f;width:17px;height:17px}
.primary{width:100%;padding:14px;border:0;border-radius:12px;background:#14632f;color:#fff;
font-size:16px;font-weight:700;cursor:pointer;box-shadow:0 10px 24px #14632f33}
.primary:hover{background:#0f5226}
.switch{text-align:center;margin:20px 0 6px;color:#5c6a61;font-size:14px}
.switch a{color:#14632f;font-weight:700;text-decoration:none}
.alt{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}
.foot{color:#7a877e;font-size:13px}
.err{background:#fdecec;border:1px solid #f0b8b8;color:#8a1f1f;padding:11px 14px;border-radius:12px}
.right{position:relative;margin:14px;border-radius:22px;overflow:hidden;color:#fff;
background:linear-gradient(160deg,#f6c177 0%,#c96f4a 26%,#5b4a68 52%,#1d2b3a 78%,#101820 100%)}
.right:before{content:'';position:absolute;inset:0;
background:radial-gradient(60% 45% at 70% 18%,#ffe9c455,transparent 70%),
repeating-linear-gradient(0deg,transparent 0 34px,#ffffff10 34px 35px)}
.pill{position:absolute;top:26px;right:26px;background:#fffffff2;color:#14201a;border-radius:999px;
padding:9px 16px;font-size:13px;font-weight:600}
.proof{position:absolute;left:44px;right:44px;bottom:44px}
.proof .stars{color:#ffd98a;letter-spacing:3px}
.proof blockquote{font-size:clamp(22px,2.4vw,32px);font-weight:700;line-height:1.3;margin:14px 0}
.proof cite{font-style:normal;color:#ffffffcc;font-size:14px}
.doc{background:#fffffff5;color:#14201a;border-radius:14px;padding:16px 18px;margin-bottom:22px;max-width:430px}
.doc b{font-size:14px}.doc p{margin:8px 0 0;font-size:14px;line-height:1.55;color:#33413a}
.doc mark{background:#ffe08a;padding:1px 4px;border-radius:4px}
.doc .cite{color:#14632f;font-weight:700}
.card{width:min(460px,92vw);margin:8vh auto;background:#fff;border:1px solid #e2e7e3;border-radius:18px;padding:30px}
.ok{background:#e8f5ec;border:1px solid #bfe3cc;padding:12px;border-radius:12px}
.small{color:#5c6a61;font-size:14px;line-height:1.6}
@media(max-width:860px){.split{grid-template-columns:1fr}.right{display:none}.left{padding:26px 22px}}
"""

def page(title, body, bare=False):
    inner = body if bare else f"<main class=card>{body}</main>"
    return f"<!doctype html><html lang=en><head><meta charset=utf-8>" \
           f"<meta name=viewport content='width=device-width,initial-scale=1'>" \
           f"<title>{html.escape(title)} · Niva</title><style>{CSS}</style></head>" \
           f"<body>{inner}</body></html>"

def login_page(err="", mode="login"):
    signup = mode == "signup"
    name_field = ("<label for=name>Name</label>"
                  "<input id=name name=name type=text autocomplete=name placeholder='Your name' required>") if signup else ""
    body = f"""<div class=split>
<section class=left>
<a class=logo href=/ style="text-decoration:none;color:inherit"><i>N</i>Niva<span>.</span></a>
<div class=form>
<h1>{'Create your account' if signup else 'Welcome back'}</h1>
<p class=sub>{'Your private documents, answered with proof.' if signup else 'Pick up your documents and cited answers where you left them.'}</p>
{('<p class=err>'+html.escape(err)+'</p>') if err else ''}
<div class=social>
<a href=/auth/google/start>Google</a>
<a href=/auth/facebook/start>Facebook</a>
</div>
<div class=or>or sign in with email</div>
<form method=post action={'/signup' if signup else '/login'}>
{name_field}
<label for=email>Email</label>
<input id=email name=email type=email autocomplete=email placeholder="you@example.com" required>
<div class=pwrow><label for=password>Password</label>
{'' if signup else '<a href=/forgot>Forgot password?</a>'}</div>
<div style="position:relative">
<input id=password name=password type=password autocomplete={'new-password' if signup else 'current-password'}
 placeholder="{'At least 8 characters' if signup else ''}" required>
<button type=button aria-label="Show password" onclick="var i=document.getElementById('password');"
"i.type=i.type==='password'?'text':'password';this.textContent=i.type==='password'?'Show':'Hide'"
 style="position:absolute;right:8px;top:50%;transform:translateY(-50%);border:0;background:none;"
"color:#14632f;font-weight:700;cursor:pointer">Show</button></div>
<label class=keep><input type=checkbox name=keep value=1 checked> Keep me signed in on this device</label>
<button class=primary type=submit>{'Create account' if signup else 'Sign in'}</button>
</form>
<p class=switch>{'Already have an account?' if signup else 'New to Niva?'}
<a href={'/login' if signup else '/signup'}>{'Sign in' if signup else 'Create a free account'}</a></p>
<div class=alt>
<form method=post action=/guest><button class=ghost type=submit>Continue as guest</button></form>
<form method=post action=/demo><button class=ghost type=submit>Try Demo</button></form>
</div>
<p class=switch style="font-size:12px">Demo — nothing is saved.</p>
</div>
<div class=foot>© 2026 Niva · Privacy · Terms</div>
</section>
<aside class=right>
<div class=pill><b>Page &amp; line proof</b> on every answer</div>
<div class=proof>
<div class=doc><b>Rent agreement.pdf</b>
<p>“Notice period kitna hai?”<br>
Either party may end this agreement with <mark>30 days written notice</mark>
<span class=cite>[1] · page 4</span></p></div>
<div class=stars>★★★★★</div>
<blockquote>Answers only from your documents — with the exact line as proof, or an honest “not found”.</blockquote>
<cite>Niva · private document Q&amp;A</cite>
</div>
</aside>
</div>"""
    return page("Create account" if signup else "Login", body, bare=True)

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
        self.send_header("Cache-Control", "no-store")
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
        if "niva_demo" in ck and ck["niva_demo"].value == "1":
            return {"name": "Demo visitor", "email": None, "provider": "demo"}
        if "niva_session" not in ck: return None
        c = db()
        row = c.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token=? AND s.expires>?""",
            (ck["niva_session"].value, int(time.time()))).fetchone()
        c.close(); return row
    def login_as(self, uid, keep=True):
        c = db(); tok = make_session(c, uid, keep); c.close()
        cookie = f"niva_session={tok}; Path=/; HttpOnly; SameSite=Lax"
        if keep: cookie += "; Max-Age=2592000"  # 30 days; unchecked = browser-session cookie
        self.redirect("/app", {"Set-Cookie": cookie})

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/": return self.static_file("index.html")
        if u.path == "/how-it-works": return self.static_file("how-it-works.html")
        if u.path == "/bring-your-key": return self.static_file("bring-your-key.html")
        if u.path.startswith("/static/"): return self.static_file(u.path[8:])
        if u.path == "/login": return self.send_html(login_page(q.get("error", "")))
        if u.path == "/signup": return self.send_html(login_page(q.get("error", ""), "signup"))
        if u.path == "/forgot":
            return self.send_html(page("Forgot password", f"""
              <h1>Forgot password</h1>
              <p class=small>Enter your account email. We will create a reset link
              valid for 30 minutes.</p>
              {('<p class=err>'+html.escape(q["error"])+'</p>') if q.get("error") else ''}
              {('<p class=ok>'+html.escape(q["ok"])+'</p>') if q.get("ok") else ''}
              <form method=post action=/forgot>
              <label for=email>Email</label>
              <input id=email name=email type=email autocomplete=email required>
              <button class=primary type=submit style="margin-top:16px">Send reset link</button>
              </form><p class=switch><a href=/login>Back to sign in</a></p>"""))
        if u.path == "/reset":
            return self.send_html(page("Reset password", f"""
              <h1>Set a new password</h1>
              {('<p class=err>'+html.escape(q["error"])+'</p>') if q.get("error") else ''}
              <form method=post action=/reset>
              <input type=hidden name=token value="{html.escape(q.get('token',''))}">
              <label for=password>New password</label>
              <input id=password name=password type=password autocomplete=new-password
               placeholder="At least 8 characters" required>
              <button class=primary type=submit style="margin-top:16px">Set new password</button>
              </form>"""))
        if u.path == "/auth/status":
            return self.send_html(json.dumps({
                "email": True, "guest": True, "demo": True, "forgot_password": True,
                "google_configured": bool(os.environ.get("GOOGLE_CLIENT_ID")),
                "facebook_configured": bool(os.environ.get("FACEBOOK_CLIENT_ID")),
                "google_redirect_uri": f"http://127.0.0.1:{PORT}/auth/google/callback",
                "facebook_redirect_uri": f"http://127.0.0.1:{PORT}/auth/facebook/callback"}))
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

    def static_file(self, name):
        # Static frontend: only plain filenames from frontend/, no traversal.
        if "/" in name or "\\" in name or name.startswith("."):
            return self.send_html(page("404", "<h1>404</h1>"), 404)
        f = ROOT / "frontend" / name
        if not f.is_file():
            return self.send_html(page("404", "<h1>404</h1><p class=small>Page not found.</p>"), 404)
        types = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", types.get(f.suffix, "application/octet-stream") + "; charset=utf-8")
        if f.suffix == ".html":
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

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
            c.commit(); c.close(); return self.login_as(uid, keep=bool(f.get('keep')))
        if u.path == "/login":
            email, pw = f.get("email", "").strip().lower(), f.get("password", "")
            user = c.execute("SELECT * FROM users WHERE email=? AND provider='email'", (email,)).fetchone()
            c.close()
            if not user or not check_pw(pw, user["password_hash"]):
                return self.send_html(login_page("Email or password is wrong."), 401)
            return self.login_as(user["id"], keep=bool(f.get("keep")))
        if u.path == "/demo":
            c.close()  # demo saves nothing: no user row, no session row
            return self.redirect("/app", {"Set-Cookie":
                "niva_demo=1; Path=/; HttpOnly; SameSite=Lax"})
        if u.path == "/guest":
            uid = c.execute("INSERT INTO users(name,provider,created_at) VALUES(?,?,?)",
                            ("Guest", "guest", int(time.time()))).lastrowid
            c.commit(); c.close(); return self.login_as(uid, keep=False)
        if u.path == "/forgot":
            email = f.get("email", "").strip().lower()
            user = c.execute("SELECT * FROM users WHERE email=? AND provider='email'",
                             (email,)).fetchone()
            if user:  # same response either way: no account enumeration
                tok = secrets.token_urlsafe(32)
                c.execute("INSERT INTO password_resets VALUES(?,?,?,0)",
                          (hashlib.sha256(tok.encode()).hexdigest(), user["id"],
                           int(time.time()) + 1800))
                c.commit()
                link = f"http://127.0.0.1:{PORT}/reset?token={tok}"
                if os.environ.get("SMTP_HOST"):
                    try:
                        msg = EmailMessage()
                        msg["Subject"] = "Reset your Niva password"
                        msg["From"] = os.environ.get("SMTP_FROM", "niva@localhost")
                        msg["To"] = email
                        msg.set_content(f"Reset your Niva password (valid 30 minutes):\n{link}")
                        with smtplib.SMTP(os.environ["SMTP_HOST"],
                                          int(os.environ.get("SMTP_PORT", "587")), timeout=20) as smtp:
                            smtp.starttls()
                            if os.environ.get("SMTP_USER"):
                                smtp.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
                            smtp.send_message(msg)
                    except Exception:
                        print(f"[niva] SMTP failed; reset link for {email}: {link}")
                else:
                    print(f"[niva] Password reset link for {email}: {link}")
            c.close()
            return self.redirect("/forgot?ok=" + urllib.parse.quote(
                "If that email has an account, a reset link was created. "
                "On localhost it is printed in the server terminal (or emailed if SMTP is set)."))
        if u.path == "/reset":
            tok, pw = f.get("token", ""), f.get("password", "")
            if len(pw) < 8:
                return self.redirect("/reset?token=" + urllib.parse.quote(tok) +
                    "&error=" + urllib.parse.quote("Password must be at least 8 characters."))
            row = c.execute("SELECT * FROM password_resets WHERE token_hash=? AND used=0 AND expires>?",
                            (hashlib.sha256(tok.encode()).hexdigest(), int(time.time()))).fetchone()
            if not row:
                c.close()
                return self.redirect("/forgot?error=" + urllib.parse.quote(
                    "Reset link expired or already used. Request a new one."))
            c.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_pw(pw), row["user_id"]))
            c.execute("UPDATE password_resets SET used=1 WHERE token_hash=?",
                      (hashlib.sha256(tok.encode()).hexdigest(),))
            c.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
            c.commit(); c.close()
            return self.redirect("/login?error=" + urllib.parse.quote(
                "Password changed. Sign in with your new password."))
        if u.path == "/logout":
            ck = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            if "niva_session" in ck:
                c.execute("DELETE FROM sessions WHERE token=?", (ck["niva_session"].value,)); c.commit()
            c.close()
            self.send_response(302); self.send_header("Location", "/login")
            self.send_header("Set-Cookie", "niva_session=; Path=/; Max-Age=0")
            self.send_header("Set-Cookie", "niva_demo=; Path=/; Max-Age=0")
            self.end_headers(); return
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
        verifier = secrets.token_urlsafe(48)
        _states[state] = (provider, time.time() + 600, verifier)
        params = {"client_id": client_id, "response_type": "code", "scope": cfg["scope"],
                  "state": state,
                  "redirect_uri": f"http://127.0.0.1:{PORT}/auth/{provider}/callback",
                  **cfg["extra"]}
        if provider == "google":
            import base64
            challenge = base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            params.update({"code_challenge": challenge, "code_challenge_method": "S256"})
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
                "redirect_uri": redirect_uri, "grant_type": "authorization_code",
                **({"code_verifier": saved[2]} if provider == "google" and len(saved) > 2 else {})}).encode()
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
    for name, env in (("Google", "GOOGLE_CLIENT_ID"), ("Facebook", "FACEBOOK_CLIENT_ID")):
        print(f"  {name} login: " + ("ready" if os.environ.get(env)
              else f"not configured (add {env} to .env, redirect "
                   f"http://127.0.0.1:{PORT}/auth/{name.lower()}/callback)"))
    srv.serve_forever()

if __name__ == "__main__":
    main()
