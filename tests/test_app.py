import os, sys, threading, unittest, urllib.request, urllib.parse
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as niva

class LocalhostLoginTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), niva.H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def req(self, path, data=None, cookie=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
            data=urllib.parse.urlencode(data).encode() if data is not None else None,
            headers={"Cookie": cookie} if cookie else {})
        class NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k): return None
        opener = urllib.request.build_opener(NoRedir)
        try:
            resp = opener.open(r, timeout=10)
            return resp.status, resp.read().decode(), resp.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), e.headers
    def test_login_page_is_classic_form(self):
        code, body, _ = self.req("/login")
        self.assertEqual(code, 200)
        for text in ["Email", "Password", "Google",
                     "Facebook", "Continue as guest", "Try Demo", "Welcome back", "Keep me signed in"]:
            self.assertIn(text, body)
    def test_signup_login_logout(self):
        email = f"t{os.getpid()}@example.com"
        code, _, h = self.req("/signup", {"name": "Test", "email": email, "password": "secret123"})
        self.assertEqual(code, 302)
        cookie = h["Set-Cookie"].split(";")[0]
        code, body, _ = self.req("/app", cookie=cookie)
        self.assertEqual(code, 200); self.assertIn("Logged in as", body)
        code, _, _ = self.req("/login", {"email": email, "password": "wrong-pass"})
        self.assertEqual(code, 401)
        code, _, h = self.req("/login", {"email": email, "password": "secret123"})
        self.assertEqual(code, 302)
    def test_google_unconfigured_is_honest(self):
        os.environ.pop("GOOGLE_CLIENT_ID", None)
        code, body, _ = self.req("/auth/google/start")
        self.assertEqual(code, 503); self.assertIn("not configured", body)
    def test_google_redirect_has_classic_confirmation(self):
        os.environ["GOOGLE_CLIENT_ID"] = "test-client-id"
        try:
            code, _, h = self.req("/auth/google/start")
            self.assertEqual(code, 302)
            loc = urllib.parse.unquote_plus(h["Location"])
            self.assertIn("accounts.google.com", loc)
            self.assertIn("prompt=select_account consent", loc)
            self.assertIn("/auth/google/callback", loc)
        finally:
            os.environ.pop("GOOGLE_CLIENT_ID", None)

    def test_landing_and_static_pages(self):
        for path, text in [("/", "Ask your documents"),
                           ("/how-it-works", "From PDF to proof"),
                           ("/bring-your-key", "Your key"),
                           ("/static/styles.css", ".hero"),
                           ("/static/main.js", "demo-q")]:
            code, body, _ = self.req(path)
            self.assertEqual(code, 200, path)
            self.assertIn(text, body, path)
        code, _, _ = self.req("/static/../app.py")
        self.assertIn(code, (400, 404))

    def test_module1_every_login_type(self):
        import hashlib, json as _json, sqlite3, time as _time
        # auth status reports every login type honestly
        code, body, _ = self.req("/auth/status")
        self.assertEqual(code, 200)
        st = _json.loads(body)
        self.assertTrue(st["email"] and st["guest"] and st["demo"] and st["forgot_password"])
        self.assertIn("/auth/google/callback", st["google_redirect_uri"])
        # facebook unconfigured is honest, like google
        os.environ.pop("FACEBOOK_CLIENT_ID", None)
        code, body, _ = self.req("/auth/facebook/start")
        self.assertEqual(code, 503); self.assertIn("not configured", body)
        # guest login works
        code, _, h = self.req("/guest", {})
        self.assertEqual(code, 302)
        code, body, _ = self.req("/app", cookie=h["Set-Cookie"].split(";")[0])
        self.assertIn("Guest", body)
        # demo saves nothing: no new user row
        c = sqlite3.connect(niva.DB_PATH)
        before = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        code, _, h = self.req("/demo", {})
        self.assertEqual(code, 302); self.assertIn("niva_demo=1", h["Set-Cookie"])
        after = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(before, after)
        code, body, _ = self.req("/app", cookie="niva_demo=1")
        self.assertIn("Demo visitor", body)
        # keep-me-signed-in controls cookie lifetime
        email = f"keep{os.getpid()}@example.com"
        code, _, h = self.req("/signup", {"name": "K", "email": email,
                                          "password": "secret123", "keep": "1"})
        self.assertIn("Max-Age=2592000", h["Set-Cookie"])
        code, _, h = self.req("/login", {"email": email, "password": "secret123"})
        self.assertNotIn("Max-Age", h["Set-Cookie"])
        # forgot -> reset -> old password dead, new password works, token single-use
        code, _, _ = self.req("/forgot", {"email": email})
        self.assertEqual(code, 302)
        row = c.execute("SELECT token_hash FROM password_resets ORDER BY expires DESC LIMIT 1").fetchone()
        self.assertIsNotNone(row)
        # plant a known token to drive the reset form end to end
        tok = "test-reset-token"
        uid = c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()[0]
        c.execute("INSERT OR REPLACE INTO password_resets VALUES(?,?,?,0)",
                  (hashlib.sha256(tok.encode()).hexdigest(), uid, int(_time.time()) + 600))
        c.commit(); c.close()
        code, _, _ = self.req("/reset", {"token": tok, "password": "newsecret456"})
        self.assertEqual(code, 302)
        code, _, _ = self.req("/login", {"email": email, "password": "secret123"})
        self.assertEqual(code, 401)
        code, _, _ = self.req("/login", {"email": email, "password": "newsecret456"})
        self.assertEqual(code, 302)
        code, _, h = self.req("/reset", {"token": tok, "password": "another789"})
        self.assertIn("/forgot", h["Location"])  # reused token rejected

if __name__ == "__main__":
    unittest.main()
