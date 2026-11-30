import fastembed

from folio.ingest.embed import FastEmbedEmbedder


def test_providers_reach_the_dense_model_only(monkeypatch):
    seen = {}

    class Dense:
        def __init__(self, name, **kw):
            seen["dense"] = kw

    class Sparse:
        def __init__(self, name, **kw):
            seen["sparse"] = kw

    monkeypatch.setattr(fastembed, "TextEmbedding", Dense)
    monkeypatch.setattr(fastembed, "SparseTextEmbedding", Sparse)
    e = FastEmbedEmbedder(providers=["CUDAExecutionProvider"])
    e._dense(), e._sparse()
    assert seen["dense"]["providers"] == ["CUDAExecutionProvider"] and "providers" not in seen["sparse"]
    seen.clear()
    FastEmbedEmbedder()._dense()
    assert "providers" not in seen["dense"]                     # CPU default: no argument passed
