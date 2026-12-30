"""HTTP client for the Grid Builder REST API."""
import base64
import hashlib
import json
import ssl
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import quote, urlencode, urlsplit

from . import config
from .config import API_PATH, Failure
from .i18n import tr

NO_ROUTE = ("Route not found. The API source (protheus/zApiGridBuilder.tlpp) is not in the REST RPO, the REST service was not restarted "
            "after compiling it, or the address is wrong.")
HTTP_428 = ("HTTP 428 from the REST service. Known cause: a broken file in the http-root folder of protheus_data. Tell the user: with the "
            "service stopped, empty that folder and start it again. Nothing was executed.")
CHECK_FIRST = "If this was a write, list the grids before repeating it: it may have been done."


class ApiError(Failure):
    def __init__(self, status, code, message):
        super().__init__(f"HTTP {status} {code}: {message}")
        self.status, self.code = status, code


class Rejected(Failure):
    """Login refused by Protheus."""


class UntrustedCertificate(Failure):
    def __init__(self, why, fingerprint):
        super().__init__(f"Untrusted server certificate ({why}). The password was not sent. If the server certificate was changed on "
                         "purpose, the user must run `gridbuilder config` again.")
        self.why, self.fingerprint = why, fingerprint


def basic(user, password):
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


def connect(profile):
    """Open connection with the certificate already verified."""
    u = urlsplit(profile["url"])
    if u.scheme == "http":
        if not profile.get("allow_http"):
            raise Failure("The address is not HTTPS and this was not accepted in `gridbuilder config`.")
        con = HTTPConnection(u.hostname, u.port, timeout=180)
    else:
        pin = profile.get("cert_sha256")
        ctx = ssl.create_default_context()
        if pin:  # self-signed certificate accepted by the user: only that exact one is valid
            ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        con = HTTPSConnection(u.hostname, u.port, timeout=180, context=ctx)
    try:
        con.connect()
    except ssl.SSLCertVerificationError as e:
        raise UntrustedCertificate(e.verify_message, _fingerprint(u))
    except OSError as e:
        raise Failure(f"REST service unreachable ({u.netloc}): {e}")
    if u.scheme == "https" and pin:
        found = hashlib.sha256(con.sock.getpeercert(True)).hexdigest()
        if found != pin:
            con.close()
            raise UntrustedCertificate("it is not the one accepted before", found)
    return con


def _fingerprint(u):
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    con = HTTPSConnection(u.hostname, u.port, timeout=30, context=ctx)
    try:
        con.connect()
        return hashlib.sha256(con.sock.getpeercert(True)).hexdigest()
    except OSError as e:
        raise Failure(f"REST service unreachable ({u.netloc}): {e}")
    finally:
        con.close()


def http(profile, method, path, body=None, auth=None, query=None):
    """One request. Returns (status, bytes)."""
    con = connect(profile)
    url = urlsplit(profile["url"]).path + API_PATH + quote(path) + ("?" + urlencode(query) if query else "")
    head = {"Accept": "application/json"}
    if auth:
        head["Authorization"] = auth
    if body is not None:
        body = json.dumps(body, ensure_ascii=False).encode()
        head["Content-Type"] = "application/json; charset=utf-8"
    try:
        con.request(method, url, body, head)
        r = con.getresponse()
        return r.status, r.read()
    except (OSError, HTTPException) as e:
        raise Failure(f"Communication with the REST service failed: {e or type(e).__name__}. {CHECK_FIRST}")
    finally:
        con.close()


def parse(status, raw):
    try:
        data = json.loads(raw.decode("utf-8", "replace"), strict=False)
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if status == 401:
        raise Rejected("Login rejected by Protheus.")
    if status == 428:
        raise Failure(HTTP_428)
    ours = "success" in data
    if status in (502, 503, 504) and not ours:
        raise Failure(f"HTTP {status}: the REST service did not answer (stopped or starting). {CHECK_FIRST}")
    if status == 404 and not ours:
        raise Failure(NO_ROUTE)
    if status >= 400 or not ours:
        raise ApiError(status, data.get("code", "?"), data.get("message") or raw[:300].decode("utf-8", "replace"))
    data.pop("success")
    return data


class Api:
    """Client of one environment. Asks for the login in the Windows dialog when it is missing or rejected."""

    def __init__(self, env):
        self.env, self._auth, self._user, self._url = env, None, "", None

    def _profile(self):
        return config.profile(config.load(), self.env)[1]

    def _ask(self, rejected=False):
        lang = config.load()["language"]
        message = tr(lang, "login_message", env=tr(lang, self.env), url=self._profile()["url"])
        a = config.ask_login(self.env, (tr(lang, "login_rejected") if rejected else "") + message, self._user)
        if a is None:
            raise Failure("The user cancelled the login. Do not retry without talking to them.")
        config.save_login(self.env, *a)
        self._user, self._auth = a[0], basic(*a)

    def change_login(self):
        """Lets the user enter another login. Cancelling keeps the current one."""
        self._ask()
        return self.call("GET", "/status")

    def call(self, method, path, body=None, query=None):
        p = self._profile()
        if self._url != p["url"]:  # never sends a cached login to an address changed by `gridbuilder config`
            self._auth, self._url = None, p["url"]
        if self._auth is None:
            saved = config.load_login(self.env)
            if saved:
                self._user, self._auth = saved[0], basic(*saved)
            else:
                # Checks certificate, service and route before bothering the user with a window
                try:
                    parse(*http(p, "GET", "/status"))
                except Rejected:
                    pass
                self._ask()
        # 401 means Protheus refused before executing, so repeating is safe. Only once: do not lock the account.
        for attempt in (1, 2):
            try:
                return parse(*http(p, method, path, body, self._auth, query))
            except Rejected:
                saved, rejected = config.load_login(self.env), self._auth
                self._auth = None
                if attempt == 1 and saved and basic(*saved) != rejected:  # changed in the terminal while this was running
                    self._user, self._auth = saved[0], basic(*saved)
                    continue
                config.delete_login(self.env)
                if attempt == 1:
                    self._ask(rejected=True)
        raise Failure("Login rejected by Protheus twice. Nothing is stored. Talk to the user before trying again.")
