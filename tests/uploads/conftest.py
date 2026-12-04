"""A whole in-memory deployment: SQLite, in-memory Qdrant, FakeEmbedder, in-memory counters, FakeRunner reader.
Uploads are processed synchronously when queued (the enqueue hook runs process_upload)."""
import io
import zipfile
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from folio.api.app import create_app
from folio.api.routers import ask as ask_router
from folio.api.routers import eval as eval_router
from folio.api.routers import uploads as up_router
from folio.db.models import Base
from folio.ingest import deps
from folio.ingest.embed import FakeEmbedder
from folio.ingest.gutenberg import CatalogEntry
from folio.ingest.pipeline import ingest_book
from folio.ingest.repo_pg import PgBookRepo
from folio.ingest.search import QdrantRetriever
from folio.reader import ClaudeReader
from folio.reader.claude_headless import FakeRunner
from folio.retrieval.pipeline import TwoStageRetriever
from folio.retrieval.routing import build_books_index
from folio.uploads import tasks
from folio.uploads.caps import Counters, MemoryRedis, get_counters

PARA = ("The airship Meridian drifted over the salt marsh while the navigator charted zeppelin currents and "
        "the cook measured out the last of the saffron rice. ")
LIB = ("Whales and ships crossed the cold northern sea while the captain studied the harpoon charts and the "
       "sailors mended every torn sail by lantern light. ")


def txt_bytes(n=12, unit=PARA) -> bytes:
    return (unit * n).encode()


def make_epub(text_a="First chapter. " * 40, text_b="Second chapter. " * 40, title="An Epub", author="E. Writer") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles></container>")
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator></metadata>"
                   '<manifest><item id="b" href="b.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="a"/><itemref idref="b"/></spine></package>')
        z.writestr("OEBPS/a.xhtml", f"<html><head><title>x</title></head><body><h1>One</h1><p>{text_a}</p></body></html>")
        z.writestr("OEBPS/b.xhtml", f"<html><body><p>{text_b}<script>evil()</script></p></body></html>")
    return buf.getvalue()


def make_docx(paras=None, title="A Docx", author="D. Writer") -> bytes:
    paras = paras or [PARA * 2, PARA * 2, PARA * 2]
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml",
                   '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{body}</w:body></w:document>")
        z.writestr("docProps/core.xml",
                   '<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f"<dc:title>{title}</dc:title><dc:creator>{author}</dc:creator></cp:coreProperties>")
    return buf.getvalue()


def make_pdf(text="Hello PDF world. " * 40, title="A Pdf", author="P. Writer") -> bytes:
    """A one-page PDF with a text layer (offsets computed, so a strict reader accepts it)."""
    esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = f"BT /F1 10 Tf 20 700 Td ({esc}) Tj ET".encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Title ({title}) /Author ({author}) >>".encode()]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def blank_pdf() -> bytes:
    from pypdf import PdfWriter
    w, buf = PdfWriter(), io.BytesIO()
    w.add_blank_page(200, 200)
    w.write(buf)
    return buf.getvalue()


@pytest.fixture
def world(tmp_path, monkeypatch):
    for k in ("UPLOAD_MAX_BYTES", "UPLOADS_PER_SESSION", "UPLOADS_PER_DAY", "UPLOAD_TTL_DAYS",
              "ASKS_PER_SESSION_PER_DAY", "ASKS_GLOBAL_PER_DAY", "FIRECRAWL_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FOLIO_UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    S = sessionmaker(engine, expire_on_commit=False)
    client, emb, repo = QdrantClient(":memory:"), FakeEmbedder(), PgBookRepo(S)
    ingest_book(CatalogEntry(id=7, title="Whale Book", author="H. M."), LIB * 12, "sha7", repo, client, emb)
    build_books_index(repo, client, emb)
    redis = MemoryRedis()
    runner = FakeRunner([{"answer": "Zeppelins.", "type": "answer", "evidence_ids": ["E1"], "confidence": 0.9}
                         for _ in range(200)])
    queued, http = [], {"client": None}

    def enqueue(upload_id):
        queued.append(upload_id)
        tasks.process_upload(upload_id, S=S, repo=repo, client=client, emb=emb, http=http["client"],
                             resolve=lambda host, port, **k: [(2, 1, 6, "", ("93.184.216.34", port))])

    app = create_app()
    o = app.dependency_overrides
    o[up_router.get_sessions] = lambda: S
    o[up_router.get_enqueue] = lambda: enqueue
    o[get_counters] = lambda: Counters(redis)
    o[deps.get_repo] = lambda: repo
    o[deps.get_qdrant] = lambda: client
    o[deps.get_retriever] = lambda: QdrantRetriever(client, emb)
    o[ask_router.get_retriever] = lambda: TwoStageRetriever(client, emb)
    o[ask_router.get_reader] = lambda: ClaudeReader(runner=runner)
    o[eval_router.get_store] = lambda: SimpleNamespace(list_runs=lambda: [], get_run=lambda i, max_results=None: None)

    def browser():                       # a fresh cookie jar = a new session
        return TestClient(app, base_url="http://testserver")

    return SimpleNamespace(app=app, S=S, client=client, emb=emb, repo=repo, redis=redis, runner=runner, queued=queued,
                           http=http, browser=browser, tmp=tmp_path, enqueue=enqueue)


def post_file(c, name, data, ctype="application/octet-stream"):
    return c.post("/uploads", files={"file": (name, data, ctype)})
