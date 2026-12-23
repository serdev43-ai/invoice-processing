#!/usr/bin/env python3
"""End-to-end check of a running demo: upload, photo, email, approval and export. Needs only Python."""

import base64
import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).parent.parent
URL = f"http://localhost:{os.environ.get('APP_PORT', '8089')}/api"
EXPECTED = json.loads((ROOT / "eval/expected.json").read_text())
RUN = uuid.uuid4().hex[:8]
browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(path, body=None, content_type="application/json"):
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    request = urllib.request.Request(URL + path, data, {"Content-Type": content_type} if data else {})
    with browser.open(request, timeout=20) as response:
        text = response.read().decode()
        return json.loads(text) if "json" in response.headers["Content-Type"] else text


def unique(name):
    """The same file is accepted only once, so every run changes the last bytes."""
    return (ROOT / "eval/documents" / name).read_bytes() + f"\n%{RUN}".encode()


def upload(name):
    head = f'--{RUN}\r\nContent-Disposition: form-data; name="file"; filename="{RUN}-{name}"\r\n\r\n'
    body = head.encode() + unique(name) + f"\r\n--{RUN}--\r\n".encode()
    call("/documents", body, f"multipart/form-data; boundary={RUN}")


SEND = """
import base64, smtplib, sys
from email.message import EmailMessage
message = EmailMessage()
message["From"], message["To"], message["Subject"] = "billing@supplier.test", "invoices@example.test", "Rechnung"
message.set_content("Rechnung im Anhang")
message.add_attachment(base64.b64decode(sys.stdin.read()), maintype="application", subtype="pdf", filename=sys.argv[1])
with smtplib.SMTP("greenmail", 3025, timeout=15) as smtp:
    smtp.send_message(message)
"""


def send_email(name):
    command = ["docker", "compose", "exec", "-T", "mail", "python", "-c", SEND, f"{RUN}-{name}"]
    subprocess.run(command, input=base64.b64encode(unique(name)), check=True, cwd=ROOT, timeout=60)


def main():
    login = {
        "email": os.environ.get("ADMIN_EMAIL", "accountant@example.test"),
        "password": os.environ.get("ADMIN_PASSWORD", "demo-password"),
    }
    call("/login", login)
    names = ["04-pl-druk.pdf", "13-uk-photo.jpg", "08-de-hosting.pdf"]
    upload(names[0])
    upload(names[1])
    send_email(names[2])

    found = {}
    for _ in range(60):
        rows = call(f"/documents?q={RUN}")["documents"]
        found = {row["file_name"].split("-", 1)[1]: row for row in rows if row["status"] != "queued"}
        if len(found) == len(names):
            break
        time.sleep(1)
    for name in names:
        actual = found.get(name, {}).get("data")
        if actual != EXPECTED[name]["data"]:
            sys.exit(f"FAIL: {name}: {actual}")
    print("OK: uploaded PDF, photo and emailed PDF are extracted correctly")

    document = call(f"/documents/{found[names[0]]['id']}")
    # A repeated run finds the same invoice from the previous run, hence accept_warnings.
    body = {"version": document["version"], "data": document["data"], "accept_warnings": True}
    call(f"/documents/{document['id']}/approve", body)
    if not any(line.startswith(f"{document['id']},") for line in call("/export.csv").splitlines()):
        sys.exit("FAIL: the approved invoice is not in the export")
    print("OK: the invoice is approved and exported")


if __name__ == "__main__":
    main()
