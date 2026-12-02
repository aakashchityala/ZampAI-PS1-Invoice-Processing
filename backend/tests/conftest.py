import pytest


@pytest.fixture(autouse=True)
def _sample_pdfs_in_tmp(tmp_path, monkeypatch):
    """Reset demo prints the sample invoices' PDFs; keep tests from writing them into the real .data folder."""
    from app import api
    monkeypatch.setattr(api, "SAMPLE_PDFS", tmp_path / "sample_pdfs")
