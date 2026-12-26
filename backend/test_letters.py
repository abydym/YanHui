import tempfile
import unittest
import uuid
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import Mock, patch

import letters as l


class Letters(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        state = patch.object(l, "STATE", Path(temp.name))
        state.start()
        self.addCleanup(state.stop)
        self.q = dict(
            op="send",
            nonce=str(uuid.uuid4()),
            confirmed=True,
            to="friend@example.org",
            subject="来信",
            text="见字好。",
            files=[dict(name="文档.txt", data="YWJj")],
            reply="<id@example.org>",
        )
        self.c = Mock()
        self.c.append.return_value = ("OK", [])
        self.cfg = dict(sender="author@example.org", name="Demo")
        self.folders = {"sent": "Sent", "drafts": "Drafts"}

    def submit(self):
        return l.submit(self.c, self.folders, self.q, self.cfg)

    def test_no_header_injection(self):
        for field in ["subject", "to", "reply"]:
            with self.assertRaises(l.mail.Problem):
                l.build(dict(self.q, **{field: "bad\r\nX: attack"}), self.cfg)

    def test_file(self):
        msg = BytesParser(policy=policy.default).parsebytes(l.build(self.q, self.cfg))
        self.assertEqual(next(msg.iter_attachments()).get_payload(decode=True), b"abc")
        self.assertEqual(msg["In-Reply-To"], self.q["reply"])
        self.assertEqual(msg["Subject"], "来信")

    @patch("letters.deliver")
    def test_once(self, send):
        self.assertEqual(self.submit()["state"], "sent")
        self.assertTrue(self.submit()["duplicate"])
        send.assert_called_once()
        self.c.append.assert_called_once()

    @patch("letters.deliver")
    def test_ambiguous(self, send):
        send.side_effect = TimeoutError()
        self.assertEqual(self.submit()["state"], "unknown")
        self.assertEqual(self.submit()["state"], "unknown")
        send.assert_called_once()

    @patch("letters.deliver")
    def test_copy_failure(self, send):
        self.c.append.side_effect = TimeoutError()
        self.assertEqual(self.submit()["state"], "accepted")
        self.assertEqual(self.submit()["state"], "accepted")
        send.assert_called_once()

    @patch("letters.deliver")
    def test_draft(self, send):
        self.q.update(op="save", to="")
        self.assertEqual(self.submit()["state"], "saved")
        send.assert_not_called()
        self.assertEqual(self.c.append.call_args.args[0], '"Drafts"')

    def test_no_broad_expunge(self):
        self.c.capabilities = ()
        self.assertFalse(l.retire(self.c, self.folders, "1.1"))
        self.c.uid.assert_not_called()
