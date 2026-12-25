"""Exercise the WSGI app offline with a short-lived test identity and a fake mailbox."""

import io
import json
import time
import unittest
from unittest.mock import Mock

import jwt
import web_server as web
from cryptography.hazmat.primitives.asymmetric import rsa


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.keys = Mock()
        cls.keys.get_signing_key_from_jwt.return_value.key = cls.private.public_key()
        cls.cfg = dict(
            host="mail.example.org",
            issuer="https://team.cloudflareaccess.com",
            audience="test",
            email="reader@example.org",
        )

    def request(
        self, query=None, *, origin="https://mail.example.org", claims=None, empty=False
    ):
        session = Mock()
        session.perform.return_value = {"items": []}
        now = int(time.time())
        payload = dict(
            iss=self.cfg["issuer"],
            sub="test",
            aud=["test"],
            type="app",
            email=self.cfg["email"],
            iat=now,
            exp=now + 60,
        )
        payload.update(claims or {})
        token = jwt.encode(
            payload, self.private, algorithm="RS256", headers={"kid": "unit"}
        )
        body = json.dumps(query or dict(op="list", box="inbox", page=0)).encode()
        env = dict(
            PATH_INFO="/yanhui/api",
            REQUEST_METHOD="POST",
            HTTP_HOST=self.cfg["host"],
            HTTP_ORIGIN=origin,
            HTTP_X_YANHUI="web",
            CONTENT_TYPE="application/json",
            CONTENT_LENGTH=str(len(body)),
            HTTP_CF_ACCESS_JWT_ASSERTION="" if empty else token,
        )
        env["wsgi.input"] = io.BytesIO(body)
        start = Mock()
        web.app(env, start, config=self.cfg, keys=self.keys, session=session)
        status, headers = start.call_args.args
        self.assertIn("no-store", dict(headers)["Cache-Control"])
        self.assertEqual(session.perform.called, status.startswith("200"))
        return int(status[:3])

    def test_list(self):
        self.assertEqual(self.request(), 200)

    def test_no_identity(self):
        self.assertEqual(self.request(empty=True), 403)

    def test_claims(self):
        for change in (
            dict(exp=1),
            dict(email="other@example.org"),
            dict(aud="wrong"),
            dict(iss="https://other.example.org"),
            dict(type="other"),
        ):
            self.assertEqual(self.request(claims=change), 403)

    def test_wrong_origin(self):
        self.assertEqual(self.request(origin="https://other.example.org"), 403)

    def test_write_denied(self):
        self.assertEqual(self.request(dict(op="send", box="inbox")), 400)
