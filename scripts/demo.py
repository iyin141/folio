"""Folio end-to-end demo with two test visitors. Standard library only.

    python scripts/demo.py [BASE_URL]        # default http://127.0.0.1:8180

Visitor A uploads a short story and asks about it; visitor B shows the privacy rule. There are no accounts: a visitor is
a browser session (the `folio_sid` cookie) that expires after 7 days. Needs the stack running and a Claude login for the
answer. It uses one upload and two answers of the visitor's daily allowance (20 answers, 5 uploads)."""
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8180").rstrip("/")

STORY = """The Lighthouse Keeper of Merrow Island
by the Folio demo (an original text, written for this walkthrough)

Anselm Pike had kept the light on Merrow Island for thirty-one winters. He lived alone in the white tower with a grey cat
called Biscuit and a brass telescope that had belonged to his grandmother.

Every morning he climbed the 212 steps to the lamp room and polished the great lens with a cloth soaked in vinegar. He
believed that salt was the lens's only enemy, and that a keeper who stopped polishing had stopped caring.

His workshop stood behind the tower. Its door was painted forest green, and inside he mended nets for the fishermen of
the mainland, who paid him in smoked mackerel and bags of flour.

In the autumn of his thirty-second year a young surveyor named Odile Marchetti arrived on the supply boat. She carried a
theodolite and a letter from the harbour office saying the lighthouse would be automated before spring.

Anselm said nothing for a long while. Then he showed her the logbook, in which he had written the weather, the ships and
the date of every night since his first. The last page of the last volume was still empty.

Odile read until the lamp came on. In the morning she told him that the harbour office could automate the light but not
the logbook, and that the island would need someone to keep it. He stayed, and she stayed with him until the first thaw.
"""


class Visitor:
    """One browser session: its own cookie jar."""

    def __init__(self, name):
        self.name = name
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, data=None, headers=None, timeout=300):
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
        try:
            with self.opener.open(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def json(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        code, raw = self.call(method, path, data, {"content-type": "application/json"} if data else None)
        return code, (json.loads(raw) if raw else None)

    def upload(self, filename, content):
        boundary = uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                "Content-Type: text/plain\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
        code, raw = self.call("POST", "/api/uploads", body, {"content-type": f"multipart/form-data; boundary={boundary}"})
        return code, json.loads(raw)

    def ask(self, question, **extra):
        """Streams POST /api/ask and returns the events by name."""
        body = json.dumps({"question": question, **extra}).encode()
        code, raw = self.call("POST", "/api/ask", body, {"content-type": "application/json"}, timeout=600)
        events, name = {}, None
        for line in raw.decode().splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                events[name] = json.loads(line[5:])
        return code, events


def say(text=""):
    print(text, flush=True)


def step(n, title):
    say(f"\n== Step {n}: {title}")


def main():
    alice, bob = Visitor("A"), Visitor("B")
    step(1, "Two visitors arrive. Each gets its own anonymous session (a cookie), not an account.")
    for v in (alice, bob):
        code, info = v.json("GET", "/api/session")
        say(f"  visitor {v.name}: GET /api/session -> {code}; answers left today: {info['asks_left_today']}, uploads: {info['uploads']}")

    step(2, "Visitor A uploads a short story (a .txt file). It becomes a private 'book' for A only.")
    code, up = alice.upload("merrow-island.txt", STORY.encode())
    say(f"  POST /api/uploads -> {code}, status '{up['status']}' (a background job will read and index it)")

    step(3, "A background job reads the file, splits it into passages, embeds them and indexes them. We poll its status.")
    last = None
    for _ in range(150):
        code, up = alice.json("GET", f"/api/uploads/{up['id']}")
        if up["status"] != last:
            say(f"  status: {up['status']}")
            last = up["status"]
        if up["status"] in ("ready", "failed"):
            break
        time.sleep(2)
    if up["status"] != "ready":
        say(f"  the job did not finish: {up.get('error')}")
        return 1
    say(f"  ready: '{up.get('title')}', book id {up['book_id']}")

    step(4, "A asks a question only the upload can answer, searching 'my uploads' only (scope 'mine').")
    q = "What colour is the door of Anselm Pike's workshop?"
    code, ev = alice.ask(q, scope="mine")
    ans = (ev.get("citations") or {}).get("answer") or {}
    say(f"  Q: {q}\n  A: {ans.get('answer')}")
    say(f"  answer type: {ans.get('type')}; evidence passages cited: {len(ev.get('citations', {}).get('evidence', []))}")
    if ev.get("citations", {}).get("evidence"):
        c = ev["citations"]["evidence"][0]["chunk"]
        say(f"  first cited passage starts: {c['text'][:90]!r}")

    step(5, "Visitor B (a different session) cannot see A's upload.")
    code, mine = bob.json("GET", "/api/uploads")
    say(f"  B: GET /api/uploads -> {code}, {len(mine)} uploads")
    code, _ = bob.json("GET", f"/api/uploads/{up['id']}")
    say(f"  B: GET A's upload by id -> {code} (404, not 403: the server does not even confirm it exists)")
    code, ev = bob.ask(q, scope="mine")
    ans = (ev.get("citations") or {}).get("answer") or {}
    say(f"  B asks the same question in 'my uploads': type '{ans.get('type')}', answer: {ans.get('answer')}")

    step(6, "A deletes the upload; its file, passages and vectors are removed.")
    code = alice.call("DELETE", f"/api/uploads/{up['id']}")[0]
    say(f"  DELETE /api/uploads/{up['id'][:8]}... -> {code}")
    code, rest = alice.json("GET", "/api/uploads")
    say(f"  A: GET /api/uploads -> {len(rest)} uploads left")
    say("\nDone. The same flow in the browser: open /uploads, drop a file, then ask with 'My uploads' selected.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
