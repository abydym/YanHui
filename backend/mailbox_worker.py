"""Read-only IMAP adapter. Only request the selected text part."""

import base64
import binascii
import imaplib
import quopri
import re
import ssl
from datetime import timedelta, timezone
from email import policy
from email.parser import BytesHeaderParser
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

PAGE = 20
LIMIT = 384 * 1024
FOLDERS = {
    "inbox": ["INBOX"],
    "sent": ["已发送", "已发送邮件", "发件箱", "Sent", "Sent Messages", "Sent Items"],
    "drafts": ["草稿箱", "草稿", "Drafts"],
}
imaplib.Commands["ID"] = ("AUTH",)


class Problem(Exception):
    pass


class LimitedIMAP(imaplib.IMAP4_SSL):
    def read(self, size):
        if size > LIMIT:
            raise Problem("large")
        return super().read(size)


def checked(pair):
    status, data = pair
    if status != "OK":
        raise Problem("imap")
    return data


def connect(config):
    client = LimitedIMAP(
        config["host"],
        config.get("port", 993),
        ssl_context=ssl.create_default_context(),
        timeout=15,
    )
    checked(client.login(config["username"], config["app_password"]))
    if "ID" in client.capabilities:
        checked(client._simple_command("ID", '("name" "YanHui Mail" "version" "0.2")'))
    return client


def modified_utf7(text):
    def encode(match):
        data = base64.b64encode(match[0].encode("utf-16-be")).decode().rstrip("=")
        return "&" + data.replace("/", ",") + "-"

    return re.sub(r"[^\x20-\x7e]+", encode, text.replace("&", "&-"))


def discover(client):
    names = {}
    for item in checked(client.list()):
        if not isinstance(item, bytes):
            continue
        found = re.match(rb'\([^)]*\) (?:"[^"]*"|NIL) (.+)', item)
        if found:
            name = found[1].strip(b'"').decode("ascii", "ignore")
            names[name.lower()] = name
    mapping = {"inbox": "INBOX"}
    for key, candidates in FOLDERS.items():
        for candidate in candidates:
            code = modified_utf7(candidate).lower()
            if code in names:
                mapping[key] = names[code]
                break
    return mapping


def open_box(client, folders, box):
    if box not in folders:
        raise Problem("folder")
    count = checked(client.select('"' + folders[box] + '"', readonly=True))
    validity = client.response("UIDVALIDITY")[1][0]
    if not validity or not validity.isdigit():
        raise Problem("identity")
    return int(count[0]), validity.decode()


def flags(meta):
    return {x.lower() for x in imaplib.ParseFlags(meta)}


def uid_of(meta):
    match = re.search(rb"\bUID (\d+)", meta, re.I)
    if not match:
        raise Problem("identity")
    return match[1].decode()


def header_info(raw, box):
    msg = BytesHeaderParser(policy=policy.default).parsebytes(raw)

    def field(name):
        try:
            return " ".join(str(msg.get(name, "")).split())[:512]
        except Exception:
            return ""

    address = field("From" if box == "inbox" else "To")
    try:
        label, addr = parseaddr(address)
    except Exception:
        label, addr = "", address
    try:
        date = parsedate_to_datetime(field("Date"))
        if date.tzinfo:
            date = date.astimezone(timezone(timedelta(hours=8)))
        date = date.strftime("%Y-%m-%d %H:%M")
    except Exception:
        date = ""
    return dict(
        name=label or addr or address or "未知联系人",
        to=addr,
        time=date,
        title=field("Subject") or "（无主题）",
    )


def page(client, box, count, version, number):
    if type(number) is not int or not 0 <= number <= 99999:
        raise Problem("request")
    number = min(number, max(0, (count - 1) // PAGE))
    end = count - number * PAGE
    rows = []
    if end:
        spec = "(UID FLAGS RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)]<0.8192>)"
        data = checked(client.fetch(f"{max(1, end - PAGE + 1)}:{end}", spec))
        for item in data:
            if not isinstance(item, tuple):
                continue
            meta, raw = item
            uid = uid_of(meta)
            state = flags(meta)
            size = re.search(rb"RFC822.SIZE (\d+)", meta)
            rows.append(
                dict(
                    id=version + "." + uid,
                    unread=b"\\seen" not in state,
                    star=b"\\flagged" in state,
                    size=int(size[1]) if size else 0,
                    **header_info(raw, box),
                )
            )
        if not rows:
            raise Problem("headers")
    rows.sort(key=lambda m: int(m["id"].split(".")[1]), reverse=True)
    return dict(
        items=rows, page=number, pages=max(1, (count + PAGE - 1) // PAGE), total=count
    )


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("head", "script", "style", "template"):
            self.skip += 1
        elif not self.skip and tag in (
            "br",
            "p",
            "li",
            "div",
            "tr",
            "hr",
            "h1",
            "h2",
            "h3",
        ):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("head", "script", "style", "template"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th") and not self.skip:
            self.out.append(" ")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def decode_text(raw, encoding, charset, html):
    if encoding == "base64":
        cleaned = re.sub(rb"\s", b"", raw)
        try:
            raw = base64.b64decode(cleaned + b"===")
        except binascii.Error:
            raw = base64.b64decode(cleaned[: len(cleaned) // 4 * 4])
    elif encoding == "quoted-printable":
        raw = quopri.decodestring(raw)
    charset = charset.lower().strip()
    if charset in ("gb2312", "gbk", "x-gbk", "cp936"):
        charset = "gb18030"
    allowed = {
        "gb18030",
        "utf-8",
        "utf8",
        "us-ascii",
        "big5",
        "iso-8859-1",
        "windows-1252",
        "iso-2022-jp",
        "shift_jis",
        "euc-kr",
        "utf-16",
    }
    if charset not in allowed:
        charset = "utf-8"
    try:
        text = raw.decode(charset)
    except UnicodeError:
        text = raw.decode("utf-8", "replace")
    if html:
        parser = PlainHTML()
        parser.feed(text)
        parser.close()
        text = "".join(parser.out)
    return re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", text.replace("\r", "")).strip()


def structure(data):
    # Parse an IMAP BODYSTRUCTURE list, including server-supplied string literals.
    pieces = []
    for part in data:
        if isinstance(part, tuple):
            meta, literal = part
            pieces.extend(
                [
                    re.sub(rb"\{\d+\}$", b"", meta),
                    b'"',
                    literal.replace(b"\\", b"\\\\").replace(b'"', b'\\"'),
                    b'"',
                ]
            )
        elif isinstance(part, bytes):
            pieces.append(part)
    raw = b"".join(pieces)
    start = re.search(rb"BODYSTRUCTURE\s+\(", raw, re.I)
    if not start:
        raise Problem("format")
    stack = []
    for match in re.finditer(
        rb'\(|\)|"(?:[^"\\]|\\.)*"|[^()"\s]+', raw[start.end() - 1 :]
    ):
        token = match[0]
        if token == b"(":
            if len(stack) > 32:
                raise Problem("format")
            stack.append([])
        elif token == b")":
            item = stack.pop()
            if not stack:
                return item
            stack[-1].append(item)
        else:
            stack[-1].append(token.strip(b'"').decode("ascii", "ignore").lower())
    raise Problem("format")


def parts(node, path=""):
    if not node:
        return
    if isinstance(node[0], list):
        for i, child in enumerate(node):
            if not isinstance(child, list):
                break
            yield from parts(child, f"{path}.{i + 1}" if path else str(i + 1))
    elif len(node) >= 7:
        params = node[2] if isinstance(node[2], list) else []
        charset = dict(zip(params[::2], params[1::2])).get("charset", "utf-8")
        attached = any(
            isinstance(v, list) and v and v[0] == "attachment" for v in node[7:]
        )
        kind = node[1] if node[0] == "text" and not attached else "other"
        yield (kind, path or "1", node[5], charset, int(node[6]))


def message(client, version, key):
    if not isinstance(key, str) or not re.fullmatch(r"\d{1,12}\.\d{1,12}", key):
        raise Problem("request")
    valid, uid = key.split(".")
    if valid != version:
        raise Problem("identity")
    meta = checked(client.uid("FETCH", uid, "(UID BODYSTRUCTURE)"))
    if not meta[0]:
        raise Problem("identity")
    items = list(parts(structure(meta)))
    other = sum(i[0] == "other" for i in items)
    for kind in ("plain", "html"):
        for typ, section, encoding, charset, size in items:
            if typ != kind or not size:
                continue
            spec = f"(UID BODY.PEEK[{section}]<0.{LIMIT}>)"
            data = checked(client.uid("FETCH", uid, spec))
            for chunk in data:
                if isinstance(chunk, tuple) and uid_of(chunk[0]) == uid:
                    text = decode_text(chunk[1], encoding, charset, kind == "html")
                    if text:
                        return dict(
                            text=text[:100000],
                            clipped=size > LIMIT or len(text) > 100000,
                            other=other,
                            html=kind == "html",
                        )
    return dict(text="", clipped=False, other=other, html=False)


def handle(client, folders, request):
    box = request.get("box")
    count, version = open_box(client, folders, box)
    if request.get("op") == "list":
        return page(client, box, count, version, request.get("page", 0))
    if request.get("op") == "read":
        return message(client, version, request.get("id"))
    raise Problem("request")


def close(client):
    if client:
        try:
            client.logout()
        except Exception:
            pass
