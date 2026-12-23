"""Watches a mailbox and sends attached invoices to the same queue as uploads."""

import email
import imaplib
import logging
import time
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr

from sqlalchemy.orm import Session

from app.config import settings
from app.db import new_session
from app.documents import Rejected, receive

log = logging.getLogger("mail")

# Signatures and logos are attached as small pictures.
MIN_IMAGE_BYTES = 30_000


def find_attachments(message: EmailMessage) -> list[tuple[str, bytes]]:
    found = []
    for part in message.walk():
        if part.is_multipart() or part.get_content_maintype() == "text":
            continue
        data = part.get_payload(decode=True) or b""
        if part.get_content_maintype() == "image" and len(data) < MIN_IMAGE_BYTES:
            continue
        found.append((part.get_filename() or "attachment", data))
    return found


def import_message(session: Session, raw: bytes) -> int:
    """Returns how many new documents the message contained."""
    message = email.message_from_bytes(raw, policy=policy.default)
    sender = parseaddr(str(message.get("From", "")))[1][:200] or None
    created = 0
    for name, data in find_attachments(message):
        try:
            created += receive(session, data, name, "email", sender)[1]
        except Rejected as error:
            log.info("Attachment skipped: %s", error.code)
    return created


def poll() -> None:
    config = settings()
    connect = imaplib.IMAP4_SSL if config.imap_ssl else imaplib.IMAP4
    with connect(config.imap_host, config.imap_port, timeout=30) as mailbox:
        mailbox.login(config.imap_username, config.imap_password)
        mailbox.select("INBOX")
        for uid in mailbox.uid("search", "UNSEEN")[1][0].split():
            # PEEK keeps the message unread until its files are safely stored.
            parts = mailbox.uid("fetch", uid, "(BODY.PEEK[])")[1]
            raw = next((part[1] for part in parts if isinstance(part, tuple)), None)
            if raw:
                with new_session() as session:
                    log.info("Message imported, new documents: %s", import_message(session, raw))
            mailbox.uid("store", uid, "+FLAGS", r"(\Seen)")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    while True:
        try:
            poll()
        except (OSError, imaplib.IMAP4.error) as error:
            log.warning("Mailbox is unavailable: %s", error)
        time.sleep(settings().imap_poll_seconds)


if __name__ == "__main__":
    main()
