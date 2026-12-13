import httpx
import pytest

from folio.ingest import gutenberg as g

CSV = '''Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves
1,Text,1971-12-01,"The Declaration",en,"Jefferson, Thomas, 1743-1826",Politics; History,E,
2,Sound,1971-12-01,Audio thing,en,,,,
10,Text,1990-01-01,Le Livre,fr,"Hugo, Victor, 1802-1885",Novel,PQ,
11,Text,1991-01-01,Alice's Adventures,en,"Carroll, Lewis, 1832-1898","Fantasy; Children",PZ,
12,Text,1992-01-01,Through the Looking-Glass,en,"Carroll, Lewis, 1832-1898",Fantasy,PZ,
13,Text,1992-01-01,Third,en,,,,
'''


def test_catalog_parse_and_select():
    cat = g.parse_catalog(CSV)
    assert sorted(cat) == [1, 10, 11, 12, 13]                      # Sound dropped
    assert cat[11].author == "Lewis Carroll" and cat[11].subjects == ["Fantasy", "Children"]
    sel = g.select_books(cat, 2, required=[10, 999], downloads={12: 500, 11: 100, 13: 5})
    assert [e.id for e in sel] == [10, 999, 12, 11]               # required first (any language, stub), then top by downloads
    assert sel[1].title == "Gutenberg #999"
    assert [e.id for e in g.select_books(cat, 2)] == [1, 11]       # no downloads file: ascending id, English only


def test_candidate_urls():
    assert g.candidate_urls(12345, "https://m/")[:2] == ["https://m/cache/epub/12345/pg12345.txt", "https://m/1/2/3/4/12345/12345-0.txt"]
    assert g.candidate_urls(5, "https://m")[1] == "https://m/0/5/5-0.txt"


class Server:
    """Range-capable fake mirror that fails the first request for some chunks."""

    def __init__(self, data: bytes, fail_first=0, files=None):
        self.data, self.fail, self.calls, self.files = data, fail_first, [], files

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req.headers.get("range"))
        if self.files is not None and req.url.path not in self.files:
            return httpx.Response(404)
        if self.fail:
            self.fail -= 1
            return httpx.Response(503)
        a, b = req.headers["range"].removeprefix("bytes=").split("-")
        a, b = int(a), int(b)
        if a >= len(self.data):
            return httpx.Response(416)
        chunk = self.data[a:b + 1]
        return httpx.Response(206, content=chunk, headers={"content-range": f"bytes {a}-{a + len(chunk) - 1}/{len(self.data)}"})


def dl_for(server, **kw):
    return g.Downloader(httpx.Client(transport=httpx.MockTransport(server)), min_interval=0, sleep=lambda s: None, chunk=100, **kw)


def test_ranged_download_retries_and_resumes(tmp_path):
    data = bytes(range(256)) * 3                                   # 768 bytes -> 8 chunks of 100
    s = Server(data, fail_first=2)
    assert dl_for(s).fetch("https://m/x.txt", tmp_path / "x.txt")
    assert (tmp_path / "x.txt").read_bytes() == data and len(s.calls) == 10   # 2 retried
    # resume: pre-existing partial file continues from its size
    s2 = Server(data)
    (tmp_path / "y.txt.part").write_bytes(data[:300])
    assert dl_for(s2).fetch("https://m/y.txt", tmp_path / "y.txt")
    assert (tmp_path / "y.txt").read_bytes() == data and s2.calls[0] == "bytes=300-399"


def test_fetch_book_registry_and_fallback_url(tmp_path):
    data = b"hello book" * 50
    s = Server(data, files={"/1/12/12.txt"})                     # only the second candidate exists
    reg = g.Registry(tmp_path / "reg.json")
    rec = g.fetch_book(12, tmp_path, reg, dl_for(s), "https://m")
    assert rec["status"] == "ok" and rec["sha256"] == g.sha256_file(tmp_path / "raw/12.txt")
    n = len(s.calls)
    assert g.fetch_book(12, tmp_path, g.Registry(tmp_path / "reg.json"), dl_for(s), "https://m") == rec   # resumable registry
    assert len(s.calls) == n                                       # no refetch
    assert g.fetch_book(13, tmp_path, reg, dl_for(Server(b"", files=set())), "https://m") is None
    assert reg.get(13)["status"] == "missing"


def test_too_large_skipped(tmp_path):
    s = Server(b"x" * 1000)
    reg = g.Registry(tmp_path / "reg.json")
    assert g.fetch_book(20, tmp_path, reg, dl_for(s), "https://m", max_bytes=500) is None
    assert reg.get(20)["status"] == "too_large" and not (tmp_path / "raw/20.txt.part").exists()


def test_rate_limit_sleeps(tmp_path):
    slept = []
    d = g.Downloader(httpx.Client(transport=httpx.MockTransport(Server(b"a" * 50))), min_interval=5, sleep=slept.append)
    d.fetch("https://m/a.txt", tmp_path / "a.txt")
    d.fetch("https://m/b.txt", tmp_path / "b.txt")
    assert any(s > 0 for s in slept)


def test_required_ids_from_eval_cache(tmp_path):
    import json
    (tmp_path / "quality_dev.jsonl").write_text(json.dumps({
        "article_id": "55", "source": "Gutenberg", "url": "https://aleph.gutenberg.org/5/55/55-h/55-h.htm",
        "questions": [{"question": "q", "question_unique_id": "u", "options": list("abcd"), "gold_label": 1}]}) + "\n")
    assert g.required_ids_from_eval_cache(tmp_path) == [55]
    f = tmp_path / "ids.txt"
    f.write_text("7\n8, 9")
    assert g.read_id_file(f) == [7, 8, 9]


def test_firecrawl_downloader(tmp_path):
    def server(req):
        body = req.read().decode()
        if "missing" in body:
            return httpx.Response(200, json={"success": True, "data": {"rawHtml": "Not Found", "metadata": {"statusCode": 404}}})
        return httpx.Response(200, json={"success": True, "data": {"rawHtml": "Title: X body", "metadata": {"statusCode": 200}}})
    d = g.FirecrawlDownloader("http://fc/", httpx.Client(transport=httpx.MockTransport(server)), min_interval=0)
    assert d.fetch("https://m/ok.txt", tmp_path / "a.txt") and (tmp_path / "a.txt").read_text() == "Title: X body"
    assert d.fetch("https://m/missing.txt", tmp_path / "b.txt") is False
    with pytest.raises(g.TooLarge):
        d.fetch("https://m/ok.txt", tmp_path / "c.txt", max_bytes=3)
