"""Loopback WSGI origin for the private /yanhui/ route. No browser secrets or mail cache."""

import json
import logging
import os
import re
import threading
from pathlib import Path

import features
import jwt
import letters
import mailbox_worker as mail
from waitress import serve

ROOT = Path(__file__).resolve().parent.parent / "dist"
BASE = "/yanhui/"
FILES = {BASE: ("text/html", ROOT / "index.html")}
for f in (ROOT / "assets").glob("*"):
    if f.suffix in (".css", ".js"):
        FILES[BASE + "assets/" + f.name] = (
            "text/css" if f.suffix == ".css" else "text/javascript",
            f,
        )
HEADERS = [
    ("Cache-Control", "private, no-store, max-age=0"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    (
        "Content-Security-Policy",
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
    ),
]


def read_config():
    path = Path.home() / ".config/yanhui/config.json"
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_uid != os.getuid()
        or path.stat().st_mode & 0o077
    ):
        raise RuntimeError(
            "Expected a private ~/.config/yanhui/config.json (chmod 600)"
        )
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if not re.fullmatch(r"[a-z0-9.-]+", cfg["host"]) or not re.fullmatch(
        r"https://[a-z0-9-]+[.]cloudflareaccess[.]com", cfg["issuer"]
    ):
        raise RuntimeError("Check host and issuer")
    if not all(cfg[k] for k in ("email", "audience")) or not all(
        cfg["imap"][k] for k in ("host", "username", "app_password")
    ):
        raise RuntimeError("Incomplete access or IMAP configuration")
    return cfg


def authorized(env, config, keys):
    token = env.get("HTTP_CF_ACCESS_JWT_ASSERTION", "")
    if (
        env.get("HTTP_HOST", "").lower() != config["host"]
        or not 0 < len(token) <= 16384
    ):
        return False
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            return False
        key = keys.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=config["issuer"],
            audience=config["audience"],
            options={"require": ["exp", "iat", "aud", "iss", "sub", "email", "type"]},
        )
        return (
            claims["iss"] == config["issuer"]
            and claims["type"] == "app"
            and bool(claims["sub"])
            and claims["email"].casefold() == config["email"].casefold()
        )
    except Exception:
        return False


class Session:
    def __init__(self, config):
        self.config = config
        self.imap = config["imap"]
        self.lock = threading.Lock()
        self.client = None
        self.timer = None

    def release(self):
        with self.lock:
            if self.timer is threading.current_thread():
                mail.close(self.client)
                self.client = None
                self.timer = None

    def perform(self, q):
        if not self.lock.acquire(timeout=6):
            return {"error": "busy"}
        try:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            for attempt in range(2):
                reused = self.client is not None
                try:
                    if not reused:
                        self.client = mail.connect(self.imap)
                        self.folders = mail.discover(self.client)
                    result = features.perform(self.client, self.folders, q, self.config)
                    self.timer = threading.Timer(55, self.release)
                    self.timer.daemon = True
                    self.timer.start()
                    return result
                except Exception as exc:
                    mail.close(self.client)
                    self.client = None
                    if isinstance(exc, mail.Problem):
                        return {"error": str(exc)}
                    if q["op"] in ("save", "send"):
                        return {"error": "uncertain"}
                    if not reused or attempt:
                        return {"error": "connection"}
        finally:
            self.lock.release()


def valid(q):
    if features.valid(q):
        return True
    if not isinstance(q, dict) or q.get("box") not in ("inbox", "sent", "drafts"):
        return False
    if q.get("op") == "list":
        return type(q.get("page")) is int and 0 <= q["page"] < 100000
    return (
        q.get("op") == "read"
        and isinstance(q.get("id"), str)
        and re.fullmatch(r"\d{1,12}\.\d{1,12}", q["id"])
    )


def app(env, start, *, config, keys, session):
    def reply(status, body=b"", kind="text/plain", extra=()):
        start(
            status,
            HEADERS
            + [
                ("Content-Type", kind + "; charset=utf-8"),
                ("Content-Length", str(len(body))),
            ]
            + list(extra),
        )
        return [body] if env["REQUEST_METHOD"] != "HEAD" else []

    if not authorized(env, config, keys):
        return reply("403 Forbidden", b"Access required")
    path = env["PATH_INFO"]
    method = env["REQUEST_METHOD"]
    if method in ("GET", "HEAD"):
        if path == BASE.rstrip("/"):
            return reply("302 Found", extra=[("Location", BASE)])
        if path in FILES:
            kind, f = FILES[path]
            return reply("200 OK", f.read_bytes(), kind)
    if method != "POST" or path != BASE + "api":
        return reply("404 Not Found")
    if (
        env.get("HTTP_ORIGIN") != "https://" + config["host"]
        or env.get("HTTP_X_YANHUI") != "web"
    ):
        return reply("403 Forbidden")
    try:
        length = int(env.get("CONTENT_LENGTH") or 0)
        if (
            env.get("CONTENT_TYPE", "").lower() != "application/json"
            or not 1 <= length <= letters.MAX_REQUEST
        ):
            raise ValueError()
        request = json.loads(env["wsgi.input"].read(length))
        if not valid(request):
            raise ValueError()
    except Exception:
        return reply("400 Bad Request")
    result = session.perform(request)
    return reply(
        "200 OK", json.dumps(result, ensure_ascii=False).encode(), "application/json"
    )


if __name__ == "__main__":
    import resource
    from functools import partial

    os.umask(0o077)
    if not (ROOT / "index.html").is_file():
        raise SystemExit("Missing dist/. Run npm run build first.")
    config = read_config()
    keys = jwt.PyJWKClient(config["issuer"] + "/cdn-cgi/access/certs", timeout=6)
    application = partial(app, config=config, keys=keys, session=Session(config))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2,) * 2)
    logging.basicConfig(level=logging.WARNING)
    serve(
        application,
        host="127.0.0.1",
        port=18081,
        threads=3,
        connection_limit=24,
        max_request_body_size=letters.MAX_REQUEST,
        max_request_header_size=32768,
        channel_timeout=65,
        expose_tracebacks=False,
        ident="YanHui",
    )
