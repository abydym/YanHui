"""Compose, synchronize drafts, and keep a durable send receipt without storing the body."""

import base64
import hashlib
import json
import re
import smtplib
import sqlite3
import ssl
import time
from contextlib import closing
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid
from pathlib import Path

import mailbox_worker as mail

STATE = Path.home() / ".local/state/yanhui"
MAX_FILE = 2 * 1024**2
MAX_REQUEST = 4 * 1024**2
ID = r"\d{1,12}\.\d{1,12}"
REF = r"<[!-;=?-~]{1,300}>"


def db():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(STATE / "receipts.db", isolation_level=None, timeout=4)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, digest TEXT, state TEXT, created INTEGER)"
    )
    return conn


def check(value):
    if not value:
        raise mail.Problem("invalid")


def clean(value, limit):
    check(
        isinstance(value, str)
        and len(value) <= limit
        and not re.search(r"[\x00-\x1f\x7f]", value)
    )
    return value.strip()


def address(value):
    addr = clean(value, 254)
    try:
        parsed = Address(addr_spec=addr)
        check(
            addr.isascii()
            and parsed.addr_spec == addr
            and bool(parsed.domain)
            and bool(parsed.username)
        )
    except Exception:
        raise mail.Problem("address") from None
    return addr


def validate(q):
    return (
        q.get("op") in ("send", "save")
        and isinstance(q.get("nonce"), str)
        and re.fullmatch(r"[a-f0-9-]{36}", q["nonce"])
        and (q["op"] == "save" or q.get("confirmed") is True)
        and isinstance(q.get("text"), str)
        and len(q["text"]) <= 100000
        and isinstance(q.get("files"), list)
        and len(q["files"]) <= 5
        and (
            not q.get("draft")
            or (isinstance(q["draft"], str) and re.fullmatch(ID, q["draft"]))
        )
    )


def build(q, smtp):
    check(validate(q))
    draft = q["op"] == "save"
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = Address(
        display_name=smtp.get("name", ""), addr_spec=address(smtp["sender"])
    )
    if q.get("to") or not draft:
        msg["To"] = address(q.get("to", ""))
    subject = clean(q.get("subject", ""), 250)
    check(draft or subject)
    check(q["text"].strip() or q["files"] or (draft and subject))
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=smtp["sender"].split("@")[-1])
    if draft:
        msg["X-YanHui-Draft"] = q["nonce"]
    if q.get("reply"):
        ref = clean(q["reply"], 304)
        check(re.fullmatch(REF, ref))
        msg["In-Reply-To"] = ref
        msg["References"] = ref
    msg.set_content(q["text"], charset="utf-8", cte="base64")
    total = 0
    for f in q["files"]:
        check(isinstance(f, dict))
        name = clean(f.get("name"), 150)
        check(name and not re.search(r"[/\\\u202a-\u202e]", name))
        try:
            raw = base64.b64decode(f["data"], validate=True)
        except Exception:
            raise mail.Problem("invalid") from None
        total += len(raw)
        check(total <= MAX_FILE)
        msg.add_attachment(
            raw, maintype="application", subtype="octet-stream", filename=name
        )
    return msg.as_bytes()


def fetch_part(c, uid, section, limit):
    data = mail.checked(c.uid("FETCH", uid, f"(UID BODY.PEEK[{section}]<0.{limit}>)"))
    for item in data:
        if isinstance(item, tuple) and mail.uid_of(item[0]) == uid:
            return item[1]
    raise mail.Problem("identity")


def headers(c, uid):
    return BytesParser(policy=policy.default).parsebytes(
        fetch_part(
            c,
            uid,
            "HEADER.FIELDS (MESSAGE-ID REPLY-TO FROM IN-REPLY-TO X-YANHUI-DRAFT)",
            8192,
        )
    )


def reply_info(c, uid):
    h = headers(c, uid)
    target = h.get("Reply-To") or h.get("From")
    ref = str(h.get("Message-ID", ""))
    return dict(
        replyTo=target.addresses[0].addr_spec
        if target and len(target.addresses) == 1
        else "",
        reference=ref if re.fullmatch(REF, ref) else "",
    )


def own_draft(c, uid):
    token = str(headers(c, uid).get("X-YanHui-Draft", ""))
    if not token:
        return False
    with closing(db()) as con:
        return bool(
            con.execute(
                "SELECT 1 FROM receipts WHERE id=? AND state='saved'", (token,)
            ).fetchone()
        )


def draft_data(c, uid):
    if not own_draft(c, uid):
        return None
    raw = fetch_part(c, uid, "", MAX_REQUEST)
    if len(raw) >= MAX_REQUEST:
        raise mail.Problem("large")
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    plain = msg.get_body(preferencelist=("plain",))
    if msg.defects or plain is None:
        return None
    return dict(
        to=str(msg.get("To", "")),
        subject=str(msg.get("Subject", "")),
        text=plain.get_content().replace("\r\n", "\n").removesuffix("\n"),
        reply=str(msg.get("In-Reply-To", "")),
        files=[
            dict(
                name=p.get_filename() or "attachment",
                data=base64.b64encode(p.get_payload(decode=True)).decode(),
            )
            for p in msg.iter_attachments()
        ],
    )


def check_draft(c, folders, key, writable=False):
    version, uid = key.split(".")
    folder = '"' + folders["drafts"] + '"'
    mail.checked(c.select(folder, readonly=not writable))
    actual = c.response("UIDVALIDITY")[1][0]
    if not actual or actual.decode() != version or not own_draft(c, uid):
        raise mail.Problem("identity")
    return uid


def retire(c, folders, key):
    if "UIDPLUS" not in c.capabilities:
        return False
    uid = check_draft(c, folders, key, True)
    mail.checked(c.uid("STORE", uid, "+FLAGS.SILENT", r"(\Deleted)"))
    mail.checked(c.uid("EXPUNGE", uid))
    return True


def deliver(cfg, to, raw):
    client = smtplib.SMTP_SSL(
        cfg["host"],
        cfg.get("port", 465),
        timeout=20,
        context=ssl.create_default_context(),
    )
    try:
        client.login(cfg["username"], cfg["password"])
        client.sendmail(cfg["sender"], [to], raw)
    finally:
        client.close()


def submit(c, folders, q, cfg):
    if not cfg:
        raise mail.Problem("disabled")
    raw = build(q, cfg)
    saving = q["op"] == "save"
    dest = "drafts" if saving else "sent"
    if dest not in folders:
        raise mail.Problem("folder")
    digest = hashlib.sha256(
        json.dumps(q, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    with closing(db()) as con:
        token = q["nonce"]
        row = con.execute(
            "SELECT digest,state FROM receipts WHERE id=?", (token,)
        ).fetchone()
        if row:
            check(row[0] == digest)
            return dict(state=row[1], duplicate=True)
        if q.get("draft"):
            check_draft(c, folders, q["draft"])
        con.execute(
            "INSERT INTO receipts VALUES(?,?,?,?)",
            (token, digest, "unknown", int(time.time())),
        )

        def record(state):
            con.execute("UPDATE receipts SET state=? WHERE id=?", (state, token))
            return dict(state=state)

        if not saving:
            try:
                deliver(cfg, q["to"], raw)
            except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused):
                return record("rejected")
            except Exception:
                return record("unknown")
            record("accepted")
        try:
            flags = r"(\Seen \Draft)" if saving else r"(\Seen)"
            mail.checked(c.append('"' + folders[dest] + '"', flags, None, raw))
        except Exception:
            return record("unknown" if saving else "accepted")
        state = "saved" if saving else "sent"
        result = record(state)
        if q.get("draft"):
            try:
                result["retained"] = not retire(c, folders, q["draft"])
            except Exception:
                result["retained"] = True
        return result
