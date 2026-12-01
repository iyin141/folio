"""File sniffing and text extraction for .txt, .epub, .pdf, .docx. Standard library except pdf (pypdf).
Every failure is an ExtractError whose message is one plain sentence for the user."""
from __future__ import annotations

import logging
import posixpath
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from .config import ACCEPTED

log = logging.getLogger("folio.uploads")

MAX_UNZIPPED = 200 * 1024 * 1024      # zip bomb guard: total uncompressed size of an epub/docx
MAX_MEMBER = 50 * 1024 * 1024
MAX_PDF_PAGES = 3000
MIN_CHARS = 500
ACCEPTED_TEXT = "Accepted files are " + ", ".join(ACCEPTED) + "."


class ExtractError(ValueError):
    pass


@dataclass
class Extracted:
    text: str
    title: str | None = None
    author: str | None = None


def ext_of(filename: str) -> str:
    return Path(filename or "").suffix.lower()


def sniff(path: Path, ext: str) -> None:
    """Check the content matches the extension. Raises ExtractError (a 400 with the accepted types)."""
    if ext not in ACCEPTED:
        raise ExtractError(f"This file type is not supported. {ACCEPTED_TEXT}")
    bad = ExtractError(f"This file does not look like a real {ext} file. {ACCEPTED_TEXT}")
    with open(path, "rb") as f:
        head = f.read(4096)
    if ext == ".pdf":
        if not head.startswith(b"%PDF-"):
            raise bad
    elif ext in (".epub", ".docx"):
        need = "META-INF/container.xml" if ext == ".epub" else "word/document.xml"
        try:
            with zipfile.ZipFile(path) as z:
                if need not in set(z.namelist()) or sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise bad
        except zipfile.BadZipFile:
            raise bad from None
    else:
        if b"\x00" in head:
            raise bad
        decode_text(path.read_bytes())


def decode_text(data: bytes) -> str:
    if b"\x00" in data:
        raise ExtractError(f"This file does not look like a text file. {ACCEPTED_TEXT}")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            raise ExtractError(f"This text file could not be decoded. {ACCEPTED_TEXT}") from None


def extract(path: Path, ext: str) -> Extracted:
    try:
        return {".txt": _txt, ".epub": _epub, ".docx": _docx, ".pdf": _pdf}[ext](path)
    except ExtractError:
        raise
    except Exception:  # noqa: BLE001 - a malformed file is the user's problem, the traceback is the log's
        log.exception("extract failed (%s)", ext)
        raise ExtractError(f"This {ext} file could not be read. It may be damaged.") from None


def _txt(path: Path) -> Extracted:
    return Extracted(decode_text(path.read_bytes()))


# ---------------------------------------------------------------- html / xml helpers
_BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "section", "article", "pre"}
_SKIP = {"script", "style", "head", "title"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag == "br":
            self.out.append("\n")
        elif tag in _BLOCK:
            self.out.append("\n\n")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    p.close()
    return tidy("".join(p.out))


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _read(z: zipfile.ZipFile, name: str) -> bytes:
    if z.getinfo(name).file_size > MAX_MEMBER:
        raise ExtractError("A part of this file is too large to read.")
    return z.read(name)


def _first_text(root: ET.Element, local_name: str) -> str | None:
    for e in root.iter():
        if _local(e.tag) == local_name and (e.text or "").strip():
            return " ".join(e.text.split())
    return None


# ---------------------------------------------------------------- epub
def _epub(path: Path) -> Extracted:
    with zipfile.ZipFile(path) as z:
        container = ET.fromstring(_read(z, "META-INF/container.xml"))
        opf_path = next((e.get("full-path") for e in container.iter() if _local(e.tag) == "rootfile"), None)
        if not opf_path:
            raise ExtractError("This epub has no book content.")
        opf = ET.fromstring(_read(z, opf_path))
        base = posixpath.dirname(opf_path)
        names = set(z.namelist())
        manifest = {e.get("id"): e.get("href") for e in opf.iter() if _local(e.tag) == "item"}
        order = [manifest.get(e.get("idref")) for e in opf.iter() if _local(e.tag) == "itemref"]
        parts = []
        for href in order:
            if not href:
                continue
            name = posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0])))
            if name in names:
                parts.append(html_to_text(_read(z, name).decode("utf-8", errors="replace")))
        return Extracted("\n\n".join(p for p in parts if p.strip()), _first_text(opf, "title"),
                         _first_text(opf, "creator"))


# ---------------------------------------------------------------- docx
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx(path: Path) -> Extracted:
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(_read(z, "word/document.xml"))
        paras = []
        for p in root.iter(_W + "p"):
            bits = []
            for e in p.iter():
                if e.tag == _W + "t":
                    bits.append(e.text or "")
                elif e.tag == _W + "tab":
                    bits.append("\t")
                elif e.tag in (_W + "br", _W + "cr"):
                    bits.append("\n")
            paras.append("".join(bits))
        title = author = None
        if "docProps/core.xml" in z.namelist():
            core = ET.fromstring(_read(z, "docProps/core.xml"))
            title, author = _first_text(core, "title"), _first_text(core, "creator")
    return Extracted(tidy("\n\n".join(paras)), title, author)


# ---------------------------------------------------------------- pdf
def _pdf(path: Path) -> Extracted:
    from pypdf import PdfReader
    r = PdfReader(str(path))
    if r.is_encrypted and not r.decrypt(""):
        raise ExtractError("This PDF is password protected, so it cannot be read.")
    text = tidy("\n\n".join((page.extract_text() or "") for page in r.pages[:MAX_PDF_PAGES]))
    if len(text.strip()) < 20:
        raise ExtractError("This PDF has no text layer (it is probably scanned).")
    meta = r.metadata
    title = ((meta.title or "").strip() or None) if meta else None
    author = ((meta.author or "").strip() or None) if meta else None
    return Extracted(text, title, author)


def check_length(text: str) -> None:
    if len(text.strip()) < MIN_CHARS:
        raise ExtractError("Not enough text to index.")
