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
            data=urllib.parse.urlencode(data).encode() if data else None,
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

if __name__ == "__main__":
    unittest.main()
