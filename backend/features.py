import re

import letters
import mailbox_worker as mail


def valid(q):
    if not isinstance(q, dict):
        return False
    op = q.get("op")
    if op in ("save", "send"):
        return letters.validate(q)
    if op == "edit":
        return (
            q.get("box") == "drafts"
            and isinstance(q.get("id"), str)
            and re.fullmatch(letters.ID, q["id"])
        )
    return False


def perform(c, folders, q, cfg):
    op = q["op"]
    if op in ("save", "send"):
        return letters.submit(c, folders, q, cfg.get("smtp"))
    if op == "edit":
        uid = letters.check_draft(c, folders, q["id"])
        return letters.draft_data(c, uid)
    result = mail.handle(c, folders, q)
    if op == "list":
        result["compose"] = bool(cfg.get("smtp"))
    if op == "read":
        uid = q["id"].split(".")[1]
        try:
            if q["box"] == "inbox":
                result.update(letters.reply_info(c, uid))
            if q["box"] == "drafts":
                result["editable"] = letters.own_draft(c, uid)
        except Exception:
            pass
    return result
