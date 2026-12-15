"""Read-only dashboard API integration with an isolated index."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import Settings, create_app
from backend.structure import embeddings
from data.demo.generate_demo import DEMO


def test_dashboard_resources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Check demo allowlist, page bounds, real keyword filtering and vector search."""
    class Encoder:
        def encode(self, texts: list[str], **kwargs: object) -> list[list[float]]:
            return [[1., 0.] for _ in texts]

    monkeypatch.setattr(embeddings, "_model", lambda *args: Encoder())
    settings = Settings(storage_dir=tmp_path, database_url=None, llm_provider="mock")
    with TestClient(create_app(settings)) as api:
        assert api.get("/demo/V4").status_code == 422
        data = api.get("/demo/V1").content
        assert data == (DEMO / "service_agreement_V1.pdf").read_bytes()
        key = api.post("/documents", files={"file": ("test.pdf", data)}).json()["id"]
        url = "/documents/" + key
        assert api.get("/indexed").json() == []
        assert api.get(url + "/pages/1/image").status_code == 404
        assert api.post(url + "/parse").status_code == 200
        page = api.get(url + "/pages/1/image")
        assert page.content == (tmp_path / "parsed" / key / "page-1.png").read_bytes()
        assert api.get(url + "/pages/3/image").status_code == 404
        assert api.post(url + "/index").status_code == 200
        assert api.get("/indexed").json() == [key]
        for mode in ["keyword", "semantic"]:
            params = dict(q="LATE FEE", mode=mode, document_id=key)
            hits = api.get("/search", params=params).json()
            assert hits and all(hit["document_id"] == key and hit["bbox"] for hit in hits)
            if mode == "keyword":
                assert len(hits) == 1 and "2%" in hits[0]["quote"]
            else:
                assert hits[0]["score"] == 1
            params["document_id"] = "absent"
            assert api.get("/search", params=params).json() == []
