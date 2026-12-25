import base64
import unittest

import mailbox_worker as worker


class Mailbox(unittest.TestCase):
    def test_body(self):
        tree = worker.structure(
            [
                b'4 (UID 42 BODYSTRUCTURE (("TEXT" "PLAIN" ("CHARSET" "GB2312") NIL NIL "BASE64" 88 1)("APPLICATION" "PDF" NIL NIL NIL "BASE64" 150000000) "MIXED"))'
            ]
        )
        parts = list(worker.parts(tree))
        self.assertEqual(parts[0], ("plain", "1", "base64", "gb2312", 88))
        self.assertEqual(parts[1][0], "other")
        raw = base64.b64encode("测试".encode("gbk"))
        self.assertEqual(worker.decode_text(raw, "base64", "gb2312", False), "测试")

    def test_html(self):
        html = b'<head><style>blue</style></head><script>run()</script><p>Hi &amp; welcome</p><img src="https://example.org">'
        self.assertEqual(
            worker.decode_text(html, "7bit", "utf-8", True), "Hi & welcome"
        )

    def test_attachment(self):
        tree = worker.structure(
            [
                b'(BODYSTRUCTURE ("TEXT" "PLAIN" NIL NIL NIL "7BIT" 22 1 NIL ("ATTACHMENT" NIL)))'
            ]
        )
        self.assertEqual(list(worker.parts(tree))[0][0], "other")

    def test_identity(self):
        for key in ["99.1", "1.*", "1.23 1:5", "1.1\r\n", "1.2.3"]:
            with self.assertRaises(worker.Problem):
                worker.message(None, "1", key)

    def test_readonly(self):
        calls = []

        class Server:
            def select(self, folder, readonly):
                calls.append(readonly)
                return "OK", [b"3"]

            def response(self, name):
                return name, [b"3"]

            def fetch(self, ids, spec):
                calls.append(spec)
                return "OK", [
                    (b"1 (UID 5 FLAGS () RFC822.SIZE 3", b"Subject: Test\r\n")
                ]

            def uid(self, op, uid, spec):
                calls.append((op, spec))
                if "BODYSTRUCTURE" in spec:
                    return "OK", [
                        b'1 (UID 5 BODYSTRUCTURE ("TEXT" "PLAIN" NIL NIL NIL "7BIT" 3 1))'
                    ]
                return "OK", [(b"1 (UID 5", b"abc")]

        server = Server()
        boxes = {"inbox": "INBOX"}
        worker.handle(server, boxes, {"op": "list", "box": "inbox", "page": 0})
        msg = worker.handle(server, boxes, {"op": "read", "box": "inbox", "id": "3.5"})
        self.assertEqual(msg["text"], "abc")
        self.assertTrue(calls[0] and calls[2])
        self.assertIn("BODY.PEEK[", calls[1])
        self.assertEqual(calls[3][0], "FETCH")
        self.assertEqual(calls[4][0], "FETCH")
        self.assertIn("BODY.PEEK[1]", calls[4][1])


if __name__ == "__main__":
    unittest.main()
