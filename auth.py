"""Sign in with Google: OAuth for desktop apps (browser + local loopback + PKCE)."""
import base64
import hashlib
import secrets
from urllib.parse import urlencode, urlparse, parse_qs

from PySide6.QtCore import QObject, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QTcpServer, QHostAddress

from ui import APP

DONE_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>%APP%</title>
<style>body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
font-family:'Segoe UI',sans-serif;background:linear-gradient(135deg,#f59e0b,#ef4444,#be185d);color:#fff}
.card{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.35);border-radius:28px;padding:48px 56px;
text-align:center;backdrop-filter:blur(12px)}h1{margin:0 0 10px;font-size:30px}p{margin:0;opacity:.85;font-size:16px}
</style></head><body><div class="card"><h1>%TITLE%</h1><p>%TEXT%</p></div></body></html>"""


class GoogleAuth(QObject):
    signed_in = Signal(dict)
    failed = Signal(str)

    def __init__(self, net, parent=None):
        super().__init__(parent)
        self.net = net
        self.server = None
        self.cid = self.secret = ""
        self.auth_url = ""

    def start(self, cid, secret):
        self.cancel()
        self.cid, self.secret = cid.strip(), secret.strip()
        self.server = QTcpServer(self)
        if not self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0):
            self.failed.emit("Could not start the sign-in helper. Try again.")
            return
        self.server.newConnection.connect(self._conn)
        self.redirect = f"http://127.0.0.1:{self.server.serverPort()}"
        self.verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b"=").decode()
        self.state = secrets.token_urlsafe(16)
        self.auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.cid, "redirect_uri": self.redirect, "response_type": "code",
            "scope": "openid email profile", "code_challenge": challenge, "code_challenge_method": "S256",
            "state": self.state, "access_type": "offline", "prompt": "select_account consent"})
        QDesktopServices.openUrl(QUrl(self.auth_url))

    def cancel(self):
        if self.server:
            self.server.close()
            self.server.deleteLater()
            self.server = None

    def _conn(self):
        while self.server and self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))

    def _read(self, sock):
        data = bytes(sock.readAll()).decode("utf-8", "replace")
        parts = data.split("\r\n", 1)[0].split(" ")
        q = parse_qs(urlparse(parts[1] if len(parts) > 1 else "/").query)
        code, state, err = q.get("code", [""])[0], q.get("state", [""])[0], q.get("error", [""])[0]
        if not code and not err:
            sock.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            sock.disconnectFromHost()
            return
        ok = bool(code) and state == self.state
        title, text = ((f"You're signed in!", f"You can close this tab and go back to {APP}.") if ok else
                       ("Sign-in cancelled", f"Go back to {APP} and try again."))
        page = (DONE_PAGE.replace("%APP%", APP).replace("%TITLE%", title).replace("%TEXT%", text)).encode("utf-8")
        sock.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\n"
                   + f"Content-Length: {len(page)}\r\n\r\n".encode() + page)
        sock.flush()
        sock.disconnectFromHost()
        self.cancel()
        if not ok:
            self.failed.emit("Sign-in was cancelled." if err else "Sign-in failed (bad state). Try again.")
            return
        self.net.post("https://oauth2.googleapis.com/token",
                      {"code": code, "client_id": self.cid, "client_secret": self.secret,
                       "redirect_uri": self.redirect, "grant_type": "authorization_code",
                       "code_verifier": self.verifier}, self._token)

    def _token(self, status, data):
        if status != 200 or not data or not data.get("access_token"):
            msg = (data or {}).get("error_description") or (data or {}).get("error") or f"HTTP {status}"
            self.failed.emit(f"Google did not accept the sign-in ({msg}). Check the Client ID and secret.")
            return
        refresh = data.get("refresh_token", "")
        self.userinfo(data["access_token"], lambda info: self.signed_in.emit(dict(info, refresh=refresh))
                      if info else self.failed.emit("Signed in, but Google did not send your profile."))

    def userinfo(self, access, cb):
        def done(status, data):
            if status == 200 and data and data.get("sub"):
                cb({k: data.get(k, "") for k in ("sub", "name", "given_name", "email", "picture")})
            else:
                cb(None)
        self.net.get("https://openidconnect.googleapis.com/v1/userinfo", done, {"Authorization": f"Bearer {access}"})

    def refresh(self, cid, secret, refresh_token, cb):
        def done(status, data):
            if status == 200 and data and data.get("access_token"):
                self.userinfo(data["access_token"], cb)
            else:
                cb(None)
        self.net.post("https://oauth2.googleapis.com/token",
                      {"client_id": cid, "client_secret": secret, "refresh_token": refresh_token,
                       "grant_type": "refresh_token"}, done)

    def revoke(self, refresh_token):
        if refresh_token:
            self.net.post("https://oauth2.googleapis.com/revoke", {"token": refresh_token}, None)
