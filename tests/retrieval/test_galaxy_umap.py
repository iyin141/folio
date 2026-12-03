import pytest


def test_umap_projection_runs_with_the_installed_scikit_learn():
    pytest.importorskip("umap")
    from folio.retrieval.galaxy_build import project

    vectors = [[float((i * j) % 7) + 1.0 for j in range(1, 9)] for i in range(20)]
    assert len(project(vectors, "umap")) == 20
