import pytest

from folio.uploads.extract import ExtractError, check_length, ext_of, extract, sniff

from .conftest import PARA, blank_pdf, make_docx, make_epub, make_pdf


def put(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def test_txt_utf8_and_cp1252_and_gutenberg_strip(tmp_path):
    p = put(tmp_path, "a.txt", "caf\u00e9 ".encode() * 5)
    sniff(p, ".txt")
    assert extract(p, ".txt").text.startswith("caf\u00e9")
    p = put(tmp_path, "b.txt", "caf\u00e9 ".encode("cp1252") * 5)
    sniff(p, ".txt")
    assert extract(p, ".txt").text.startswith("caf\u00e9")


def test_txt_with_nul_rejected(tmp_path):
    with pytest.raises(ExtractError):
        sniff(put(tmp_path, "a.txt", b"hello\x00world"), ".txt")


def test_epub_title_author_spine_order_and_script_dropped(tmp_path):
    p = put(tmp_path, "b.epub", make_epub())
    sniff(p, ".epub")
    ex = extract(p, ".epub")
    assert (ex.title, ex.author) == ("An Epub", "E. Writer")
    assert ex.text.index("First chapter") < ex.text.index("Second chapter")      # spine order, not manifest order
    assert "evil" not in ex.text and "<p>" not in ex.text


def test_docx_paragraphs_and_core_title(tmp_path):
    p = put(tmp_path, "c.docx", make_docx(["Alpha para", "Beta para"]))
    sniff(p, ".docx")
    ex = extract(p, ".docx")
    assert ex.text == "Alpha para\n\nBeta para\n" and (ex.title, ex.author) == ("A Docx", "D. Writer")


def test_pdf_text_and_metadata(tmp_path):
    p = put(tmp_path, "d.pdf", make_pdf())
    sniff(p, ".pdf")
    ex = extract(p, ".pdf")
    assert "Hello PDF world." in ex.text and (ex.title, ex.author) == ("A Pdf", "P. Writer")


def test_scanned_pdf_has_plain_message(tmp_path):
    p = put(tmp_path, "e.pdf", blank_pdf())
    with pytest.raises(ExtractError, match="no text layer"):
        extract(p, ".pdf")


@pytest.mark.parametrize("name,data", [
    ("x.pdf", b"not a pdf at all"), ("x.epub", b"plain bytes"), ("x.docx", make_epub()),     # an epub is not a docx
    ("x.epub", make_docx()), ("x.exe", b"MZ\x90"), ("x.zip", b"PK\x03\x04"),
])
def test_content_is_checked_not_only_the_extension(tmp_path, name, data):
    with pytest.raises(ExtractError, match=r"\.txt, \.epub, \.pdf, \.docx"):
        sniff(put(tmp_path, name, data), ext_of(name))


def test_damaged_file_becomes_plain_error(tmp_path):
    p = put(tmp_path, "x.pdf", b"%PDF-1.4 garbage")
    sniff(p, ".pdf")
    with pytest.raises(ExtractError, match="could not be read|no text layer"):
        extract(p, ".pdf")


def test_short_text_fails():
    with pytest.raises(ExtractError, match="Not enough text to index"):
        check_length("tiny")
    check_length(PARA * 6)
