import os

os.environ.setdefault("FOLIO_EMBEDDINGS", "fake")      # tests never call an embeddings API
