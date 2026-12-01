import asyncio
import json

import httpx
import pytest
from qdrant_client import models as qm
from sqlalchemy import select

from folio.api.limits import BodyLimit
from folio.api.routers import uploads as up_router
from folio.contracts import UPLOAD_BOOK_ID_BASE, MethodConfig
from folio.db.models import Upload as UploadRow
from folio.ingest import index
from folio.ingest.search import QdrantRetriever
from folio.retrieval.pipeline import TwoStageRetriever
from folio.uploads import store
from folio.uploads.session import owner_key
from folio.uploads.tasks import purge_expired

from .conftest import PARA, blank_pdf, make_docx, make_epub, make_pdf, post_file, txt_bytes

Q = "zeppelin navigator saffron airship"


def upload_ok(c, name="story.txt", data=None):
    r = post_file(c, name, data or txt_bytes())
    assert r.status_code == 202, r.text
    return r.json()


def ready(c, name="story.txt", data=None):
    return c.get(f"/uploads/{upload_ok(c, name, data)['id']}").json()


def sse(text):
    out = []
    for block in text.strip().split("\n\n"):
        d = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((d["event"], json.loads(d["data"])))
    return out


def ask(c, q=Q, **body):
    r = c.post("/ask", json={"question": q, **body})
    assert r.status_code == 200
    return sse(r.text)


def cited_books(events):
    return {h["chunk"]["book_id"] for e, d in events if e == "retrieval" for h in d["hits"]}


# ---------------------------------------------------------------- session and the happy path
def test_session_sets_cookie_and_reports_limits(world):
    c = world.browser()
    r = c.get("/session")
    cookie = r.headers["set-cookie"]
    assert "folio_sid=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=604800" in cookie
    assert "Secure" not in cookie
    body = r.json()
    assert body["uploads"] == 0 and body["asks_left_today"] == 20
    assert body["limits"]["accepted"] == [".txt", ".epub", ".pdf", ".docx"] and body["limits"]["links_enabled"] is False
    assert "set-cookie" not in c.get("/session").headers                       # the cookie is kept, not re-issued
    https = world.browser().get("/session", headers={"x-forwarded-proto": "https"})
    assert "Secure" in https.headers["set-cookie"]


def test_malformed_cookie_is_replaced(world):
    c = world.browser()
    c.cookies.set("folio_sid", "short")
    assert "folio_sid=" in c.get("/session").headers["set-cookie"]


def test_the_raw_sid_is_never_stored(world):
    c = world.browser()
    up = upload_ok(c)
    sid = c.cookies["folio_sid"]
    with world.S() as s:
        row = s.get(UploadRow, up["id"])
        assert row.owner != sid and len(row.owner) == 32 and row.owner == owner_key(sid)
    assert all(sid not in k for k in world.redis.data)
    assert all(sid not in str(p) for p in (world.tmp / "uploads").rglob("*"))
    pts, _ = world.client.scroll("books", limit=50, with_payload=True)
    assert all(sid not in json.dumps(p.payload) for p in pts)


@pytest.mark.parametrize("name,data", [("a.txt", txt_bytes()), ("a.epub", make_epub()), ("a.docx", make_docx()),
                                       ("a.pdf", make_pdf(PARA * 6))])
def test_each_type_reaches_ready_and_is_readable(world, name, data):
    c = world.browser()
    first = upload_ok(c, name, data)
    assert first["status"] == "queued" and first["kind"] == "file" and first["source"] == name
    up = c.get(f"/uploads/{first['id']}").json()
    assert up["status"] == "ready", up
    assert up["book_id"] >= UPLOAD_BOOK_ID_BASE and up["title"]
    book = c.get(f"/books/{up['book_id']}").json()["book"]
    assert book["uploaded"] is True and book["n_chunks"] > 0
    assert c.get(f"/books/{up['book_id']}/passage", params={"start": 0, "end": 40}).status_code == 200
    ids = [b["id"] for b in c.get("/books").json()["items"]]
    assert up["book_id"] in ids and 7 in ids


def test_fallback_title_is_filename_without_extension(world):
    assert ready(world.browser(), "My Story.txt")["title"] == "My Story"


def test_list_newest_first_this_session_only(world):
    a, b = world.browser(), world.browser()
    first, second = upload_ok(a, "one.txt"), upload_ok(a, "two.txt")
    upload_ok(b, "other.txt")
    assert [u["id"] for u in a.get("/uploads").json()] == [second["id"], first["id"]]
    assert len(b.get("/uploads").json()) == 1


def test_client_filename_never_reaches_a_path(world):
    c = world.browser()
    up = upload_ok(c, "../../etc/passwd.txt")
    assert up["source"] == "passwd.txt"
    files = [p for p in (world.tmp / "uploads").rglob("*") if p.is_file()]
    assert [p.name for p in files] == ["original.txt"]
    assert all(p.resolve().is_relative_to((world.tmp / "uploads").resolve()) for p in files)


# ---------------------------------------------------------------- isolation
def test_isolation_between_sessions(world):
    a, b, anon = world.browser(), world.browser(), world.browser()
    b.get("/session")
    up = ready(a)
    bid = up["book_id"]
    assert b.get(f"/uploads/{up['id']}").status_code == 404                       # 404, never 403
    assert b.delete(f"/uploads/{up['id']}").status_code == 404
    assert anon.get(f"/uploads/{up['id']}").status_code == 404
    for c in (b, anon):
        assert c.get(f"/books/{bid}").status_code == 404
        assert c.get(f"/books/{bid}/passage", params={"start": 0, "end": 10}).status_code == 404
        assert c.get(f"/books/{bid}/citations", params={"start": 0, "end": 10}).status_code == 404
        assert bid not in [x["id"] for x in c.get("/books").json()["items"]]
        assert c.get("/books").json()["total"] == 1
        hits = c.get("/search", params={"q": Q, "k": 20}).json()["hits"]
        assert hits and all(h["chunk"]["book_id"] < UPLOAD_BOOK_ID_BASE for h in hits)
        assert c.get("/search", params={"q": "zeppelin", "book_id": bid}).json()["hits"] == []
        ev = ask(c, book_id=bid)                                                    # someone else's book id, explicit
        assert bid not in cited_books(ev)
        assert not any(bk["book"]["id"] == bid for e, d in ev if e == "routing" for bk in d["books"])
    assert a.get(f"/books/{bid}").status_code == 200                                # the owner still sees it
    assert any(h["chunk"]["book_id"] == bid for h in a.get("/search", params={"q": Q, "k": 20}).json()["hits"])
    assert a.get(f"/books/{bid}/citations", params={"start": 0, "end": 10}).status_code == 200


def test_routing_obeys_the_same_filter(world):
    a = world.browser()
    bid = ready(a)["book_id"]
    key_a = owner_key(a.cookies["folio_sid"])
    cfg = MethodConfig(name="t", two_stage=True, route_top_b=5, top_k=20)
    r = TwoStageRetriever(world.client, world.emb)

    def routed(owner):
        return [x.book.id for x in r.retrieve(Q, cfg, owner=owner).routed_books]

    assert bid in routed(key_a)
    assert bid not in routed(None) and bid not in routed("f" * 32) and bid not in routed("mine:" + "f" * 32)
    assert routed("mine:" + key_a) == [bid]
    # the books collection itself is filtered, not only the passage votes
    assert bid not in r.router._search_books(Q, 20, None) and bid in r.router._search_books(Q, 20, key_a)
    assert bid not in r.router.fetch_books([bid], None) and bid in r.router.fetch_books([bid], key_a)


def test_ask_scopes(world):
    a = world.browser()
    bid = ready(a)["book_id"]
    assert bid in cited_books(ask(a)) and bid in cited_books(ask(a, scope="all"))
    assert cited_books(ask(a, scope="mine")) == {bid}
    assert cited_books(ask(a, scope="library")) == {7}


def test_evals_and_cookieless_retrieval_see_only_the_shared_library(world):
    a = world.browser()
    bid = ready(a)["book_id"]
    r = TwoStageRetriever(world.client, world.emb)
    for cfg in (MethodConfig(name="hybrid", top_k=50), MethodConfig(name="ts", two_stage=True, top_k=50)):
        res = r.retrieve(Q, cfg)                                                    # how the eval runner calls it
        assert res.hits and all(h.chunk.book_id != bid for h in res.hits)
    res = QdrantRetriever(world.client, world.emb).retrieve("zeppelin navigator", MethodConfig(name="h", top_k=50))
    assert all(h.chunk.book_id != bid for h in res.hits)


# ---------------------------------------------------------------- limits
def test_unsupported_and_disguised_files_are_400(world):
    c = world.browser()
    r = post_file(c, "tool.exe", b"MZ")
    assert r.status_code == 400 and ".txt, .epub, .pdf, .docx" in r.json()["detail"]
    assert post_file(c, "fake.pdf", b"just text " * 100).status_code == 400
    assert post_file(c, "bin.txt", b"abc\x00def" * 100).status_code == 400
    assert post_file(c, "empty.txt", b"").status_code == 400
    assert c.get("/uploads").json() == []
    assert not list((world.tmp / "uploads").rglob("original*"))                      # rejected files are not kept
    assert c.get("/session").json()["uploads_today"] == 0                           # and do not use up the day


def test_too_large_is_413_and_nothing_is_kept(world, monkeypatch):
    monkeypatch.setenv("UPLOAD_MAX_BYTES", "5000")
    c = world.browser()
    assert post_file(c, "ok.txt", b"x" * 4000).status_code == 202
    r = post_file(c, "big.txt", b"y" * 6000)                                         # over the cap, inside the body slack
    assert r.status_code == 413 and "too large" in r.json()["detail"]
    assert post_file(c, "huge.txt", b"y" * 200_000).status_code == 413               # refused from Content-Length
    assert len(c.get("/uploads").json()) == 1
    assert len(list((world.tmp / "uploads").rglob("original*"))) == 1


def test_body_limit_stops_a_body_without_content_length(monkeypatch):
    monkeypatch.setenv("UPLOAD_MAX_BYTES", "1000")
    read = []

    async def app(scope, receive, send):
        while True:
            m = await receive()
            if m["type"] != "http.request":
                raise RuntimeError("client went away")
            read.append(len(m["body"]))
            if not m.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    sent = []
    chunks = [{"type": "http.request", "body": b"z" * 40_000, "more_body": True} for _ in range(10)]

    async def receive():
        return chunks.pop(0) if chunks else {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        sent.append(m)

    asyncio.run(BodyLimit(app)({"type": "http", "method": "POST", "path": "/uploads", "headers": []}, receive, send))
    assert sent[0]["status"] == 413 and sum(read) <= 80_000 and len(chunks) > 5      # stopped early, not read to the end


def test_upload_count_limit_429(world, monkeypatch):
    monkeypatch.setenv("UPLOADS_PER_SESSION", "2")
    c = world.browser()
    a = upload_ok(c, "1.txt")
    upload_ok(c, "2.txt")
    r = post_file(c, "3.txt", txt_bytes())
    assert r.status_code == 429 and "Delete one" in r.json()["detail"]
    assert c.delete(f"/uploads/{a['id']}").status_code == 204
    assert post_file(c, "3.txt", txt_bytes()).status_code == 202


def test_daily_upload_limit_429(world, monkeypatch):
    monkeypatch.setenv("UPLOADS_PER_DAY", "2")
    c = world.browser()
    upload_ok(c, "1.txt")
    second = upload_ok(c, "2.txt")["id"]
    r = post_file(c, "3.txt", txt_bytes())
    assert r.status_code == 429 and "tomorrow" in r.json()["detail"]
    c.delete(f"/uploads/{second}")                                                    # deleting does not give the day back
    assert post_file(c, "4.txt", txt_bytes()).status_code == 429
    assert post_file(world.browser(), "x.txt", txt_bytes()).status_code == 202       # the limit is per session


def test_uploads_fail_closed_when_redis_is_down(world, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_BASE_URL", "http://fc:3002")
    c = world.browser()
    c.get("/session")
    world.redis.down = True
    assert post_file(c, "a.txt", txt_bytes()).status_code == 503
    assert c.post("/uploads/url", json={"url": "https://example.com/x"}).status_code == 503
    assert c.get("/session").json()["asks_left_today"] == 0
    assert not list((world.tmp / "uploads").rglob("original*")) and c.get("/uploads").json() == []


def test_enqueue_failure_leaves_nothing_behind(world):
    def boom(_id):
        raise ConnectionError("broker down")
    world.app.dependency_overrides[up_router.get_enqueue] = lambda: boom
    c = world.browser()
    assert post_file(c, "a.txt", txt_bytes()).status_code == 503
    assert c.get("/uploads").json() == [] and not list((world.tmp / "uploads").rglob("original*"))


# ---------------------------------------------------------------- failures in the worker
def test_scanned_pdf_and_short_text_fail_with_plain_sentences(world):
    c = world.browser()
    pdf = ready(c, "s.pdf", blank_pdf())
    assert pdf["status"] == "failed" and pdf["error"] == "This PDF has no text layer (it is probably scanned)."
    short = ready(c, "short.txt", b"only a few words here " * 3)
    assert short["status"] == "failed" and short["error"] == "Not enough text to index." and short["book_id"] is None


def test_unexpected_error_hides_the_traceback_and_cleans_up(world, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr("folio.uploads.tasks.index_books", boom)
    up = ready(world.browser())
    assert up["status"] == "failed" and "secret" not in up["error"] and "Traceback" not in up["error"]
    owned = qm.Filter(must_not=[qm.IsEmptyCondition(is_empty=qm.PayloadField(key="owner"))])
    assert world.client.count("chunks", count_filter=owned, exact=True).count == 0   # no orphan points left behind


# ---------------------------------------------------------------- links
def firecrawl(data, status=200, calls=None):
    def handler(req: httpx.Request):
        if calls is not None:
            calls.append(json.loads(req.content))
        return httpx.Response(status, json={"success": True, "data": data})
    return httpx.Client(transport=httpx.MockTransport(handler))


def public_dns(monkeypatch):
    monkeypatch.setattr("socket.getaddrinfo", lambda h, p, **k: [(2, 1, 6, "", ("93.184.216.34", p))])


def test_links_disabled_without_firecrawl_url(world):
    r = world.browser().post("/uploads/url", json={"url": "https://example.com/a"})
    assert r.status_code == 503 and "not enabled" in r.json()["detail"]


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/", "http://localhost/", "https://x.example:8443/",
                                 "https://u:p@example.com/", "ftp://example.com/", "http://[::1]/", "http://10.0.0.1/"])
def test_blocked_links_are_400_and_cost_nothing(world, monkeypatch, url):
    monkeypatch.setenv("FIRECRAWL_BASE_URL", "http://fc:3002")
    c = world.browser()
    r = c.post("/uploads/url", json={"url": url})
    assert r.status_code == 400 and world.queued == []
    assert c.get("/session").json()["uploads_today"] == 0


def test_link_upload_markdown_and_plain_text(world, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_BASE_URL", "http://fc:3002/")
    public_dns(monkeypatch)
    calls = []
    md = "# Heading\n\n![pic](http://img/x.png)\n\n" + ("See [the airship](http://x/y) drift over the marsh. " * 20)
    world.http["client"] = firecrawl({"markdown": md, "rawHtml": "<html>x</html>", "metadata": {
        "statusCode": 200, "contentType": "text/html", "sourceURL": "https://example.com/a", "title": "Airships"}}, calls=calls)
    c = world.browser()
    r = c.post("/uploads/url", json={"url": "https://example.com/a"})
    assert r.status_code == 202 and r.json()["kind"] == "url" and r.json()["status"] == "queued"
    assert calls[0] == {"url": "https://example.com/a", "formats": ["markdown", "rawHtml"], "timeout": 150000}
    up = c.get(f"/uploads/{r.json()['id']}").json()
    assert up["status"] == "ready" and up["title"] == "Airships" and up["source"] == "https://example.com/a"
    text = world.repo.text(up["book_id"])
    assert "the airship drift" in text and "http" not in text and "pic" not in text

    world.http["client"] = firecrawl({"markdown": "ignored", "rawHtml": PARA * 10, "metadata": {
        "statusCode": 200, "contentType": "text/plain; charset=utf-8", "url": "https://example.com/t.txt"}})
    r = c.post("/uploads/url", json={"url": "https://example.com/t.txt"})
    up = c.get(f"/uploads/{r.json()['id']}").json()
    assert up["status"] == "ready" and up["title"] == "https://example.com/t.txt"
    assert world.repo.text(up["book_id"]).strip() == (PARA * 10).strip()              # rawHtml used unchanged


def test_final_url_that_fails_the_guard_fails_the_upload(world, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_BASE_URL", "http://fc:3002")
    public_dns(monkeypatch)
    world.http["client"] = firecrawl({"markdown": PARA * 10, "metadata": {
        "statusCode": 200, "contentType": "text/html", "sourceURL": "https://example.com/a",
        "url": "http://169.254.169.254/latest/meta-data/"}})
    c = world.browser()
    r = c.post("/uploads/url", json={"url": "https://example.com/a"})
    up = c.get(f"/uploads/{r.json()['id']}").json()
    assert up["status"] == "failed" and "private address" in up["error"] and up["book_id"] is None


def test_firecrawl_errors_become_plain_sentences(world, monkeypatch):
    monkeypatch.setenv("FIRECRAWL_BASE_URL", "http://fc:3002")
    public_dns(monkeypatch)
    c = world.browser()
    world.http["client"] = firecrawl({}, status=500)
    up = c.get(f"/uploads/{c.post('/uploads/url', json={'url': 'https://example.com/a'}).json()['id']}").json()
    assert up["status"] == "failed" and "could not be fetched" in up["error"]
    world.http["client"] = firecrawl({"markdown": "x", "metadata": {"statusCode": 404}})
    up = c.get(f"/uploads/{c.post('/uploads/url', json={'url': 'https://example.com/b'}).json()['id']}").json()
    assert up["status"] == "failed" and "404" in up["error"]


def test_worker_rechecks_the_url_before_fetching(world, monkeypatch):
    """A row with a private URL (API bypassed) is refused by the worker's own guard, with no request sent."""
    monkeypatch.setenv("FIRECRAWL_BASE_URL", "http://fc:3002")
    calls = []
    world.http["client"] = firecrawl({}, calls=calls)
    c = world.browser()
    c.get("/session")
    store.create(world.S, "a" * 32, owner_key(c.cookies["folio_sid"]), "url", "http://10.0.0.9/admin", None)
    world.enqueue("a" * 32)
    up = c.get("/uploads/" + "a" * 32).json()
    assert up["status"] == "failed" and calls == []


# ---------------------------------------------------------------- asks
def test_21st_ask_is_rate_limited_and_never_calls_claude(world):
    c = world.browser()
    ready(c)
    for i in range(20):
        assert ask(c)[-1][0] == "citations", i
    assert world.runner.calls == 20
    ev = ask(c)
    names = [n for n, _ in ev]
    assert names[:2] == ["routing", "retrieval"] and names[-1] == "error"           # retrieval still streamed
    assert ev[-1][1]["code"] == "rate_limited" and "limit" in ev[-1][1]["message"]
    assert world.runner.calls == 20                                                  # the reader was not called
    assert c.get("/session").json()["asks_left_today"] == 0


def test_session_cap_is_per_session(world, monkeypatch):
    monkeypatch.setenv("ASKS_PER_SESSION_PER_DAY", "1")
    a, b = world.browser(), world.browser()
    a.get("/session")
    b.get("/session")
    assert ask(a)[-1][0] == "citations"
    assert ask(a)[-1][1]["code"] == "rate_limited"
    assert ask(b)[-1][0] == "citations"


def test_global_cap(world, monkeypatch):
    monkeypatch.setenv("ASKS_GLOBAL_PER_DAY", "2")
    a, b = world.browser(), world.browser()
    a.get("/session")
    b.get("/session")
    assert ask(a)[-1][0] == "citations" and ask(b)[-1][0] == "citations"
    assert ask(a)[-1][1]["code"] == "rate_limited" and ask(b)[-1][1]["code"] == "rate_limited"
    assert world.runner.calls == 2
    assert all(v >= 0 for v in world.redis.data.values())                            # refused asks give their count back


def test_ask_fails_closed_when_redis_is_down(world):
    c = world.browser()
    c.get("/session")
    world.redis.down = True
    ev = ask(c)
    assert ev[0][0] == "routing" and ev[-1][1]["code"] == "rate_limited" and world.runner.calls == 0


def test_no_evidence_does_not_count(world):
    c = world.browser()
    c.get("/session")
    ev = ask(c, scope="mine")                                                        # no uploads: nothing retrieved
    assert ev[-1][0] == "citations" and ev[-1][1]["answer"]["type"] == "not_found"
    assert world.runner.calls == 0 and c.get("/session").json()["asks_left_today"] == 20


def test_cookieless_asks_share_one_bucket(world, monkeypatch):
    monkeypatch.setenv("ASKS_PER_SESSION_PER_DAY", "1")
    assert ask(world.browser())[-1][0] == "citations"
    assert ask(world.browser())[-1][1]["code"] == "rate_limited"                    # dropping the cookie is no way round


# ---------------------------------------------------------------- delete and expiry
def disk_files(world):
    return [p for p in (world.tmp / "uploads").rglob("*") if p.is_file()]


def points(world, bid):
    return index.count_book(world.client, bid), len(world.client.retrieve("books", [bid]))


def test_delete_removes_everything(world):
    c = world.browser()
    up = ready(c)
    bid = up["book_id"]
    n_chunks, n_books = points(world, bid)
    assert disk_files(world) and n_chunks > 0 and n_books == 1
    assert c.delete(f"/uploads/{up['id']}").status_code == 204
    assert c.get(f"/uploads/{up['id']}").status_code == 404 and c.get(f"/books/{bid}").status_code == 404
    assert points(world, bid) == (0, 0) and not disk_files(world)
    assert world.repo.text(bid) is None and world.repo.get(bid) is None
    assert 7 in [b["id"] for b in c.get("/books").json()["items"]]                   # the library is untouched
    assert c.get("/search", params={"q": "whales harpoon"}).json()["hits"]


def test_purge_expired_removes_rows_files_books_and_points(world):
    c = world.browser()
    old, new = ready(c, "old.txt"), ready(c, "new.txt")
    with world.S.begin() as s:
        s.get(UploadRow, old["id"]).expires_at = store.now().replace(year=2020)
    assert old["id"] not in [u["id"] for u in c.get("/uploads").json()]              # expired rows are hidden at once
    assert store.purge_expired(world.S, world.repo, world.client) == 1
    assert points(world, old["book_id"]) == (0, 0) and world.repo.get(old["book_id"]) is None
    with world.S() as s:
        assert s.get(UploadRow, old["id"]) is None and s.get(UploadRow, new["id"]) is not None
    assert len(disk_files(world)) == 1 and points(world, new["book_id"])[0] > 0
    assert world.client.count("chunks", exact=True).count > 0                        # shared library intact
    assert purge_expired(S=world.S, repo=world.repo, client=world.client) == 0
    assert len(world.S().scalars(select(UploadRow)).all()) == 1


def test_ttl_sets_expiry_and_cookie_age(world, monkeypatch):
    monkeypatch.setenv("UPLOAD_TTL_DAYS", "3")
    from datetime import datetime, timedelta, timezone
    up = upload_ok(world.browser())
    left = datetime.fromisoformat(up["expires_at"]) - datetime.now(timezone.utc)
    assert timedelta(days=2, hours=23) < left <= timedelta(days=3)
    assert "Max-Age=259200" in world.browser().get("/session").headers["set-cookie"]


def test_book_ids_come_from_the_upload_range_and_grow(world):
    c = world.browser()
    a, b = ready(c, "1.txt")["book_id"], ready(c, "2.txt")["book_id"]
    assert UPLOAD_BOOK_ID_BASE <= a < b


def test_worker_wiring():
    from folio.worker import app
    app.loader.import_default_modules()
    assert app.amqp.router.route({}, "folio.uploads.tasks.process_upload")["queue"].name == "uploads"
    assert app.conf.beat_schedule["purge-expired-uploads"]["schedule"] == 3600.0
    assert "folio.uploads.tasks.process_upload" in app.tasks and "folio.uploads.tasks.purge_expired" in app.tasks
