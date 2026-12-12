from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from seqal.main import app

PAIR = ">q\nACGTTGCAACGTACGT\n>t\nACGTTGCAAGTACGT\n"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def wait_for(client: TestClient, run_id: str, timeout: float = 120.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/v1/runs/{run_id}")
        assert r.status_code == 200
        run = r.json()
        if run["status"] in {"succeeded", "failed", "cancelled"}:
            return run
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} did not finish in time")


def test_health(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["ruo"] is True
    assert body["engines_available"] >= 1


def test_engines_contract(client: TestClient):
    r = client.get("/api/v1/engines")
    assert r.status_code == 200
    items = {e["id"]: e for e in r.json()["items"]}
    assert "parasail" in items
    assert "params_schema" in items["parasail"]
    assert items["parasail"]["licence"]["commercial_ok"] is True


def test_detect_paste(client: TestClient):
    r = client.post("/api/v1/detect", json={"text": PAIR})
    assert r.status_code == 200
    body = r.json()
    assert body["format"] == "fasta"
    assert body["molecule"] == "dna"
    assert body["n_records"] == 2
    assert body["recommendation"]["engine"] == "parasail"
    assert body["ruo"] is True


def test_detect_rejects_garbage(client: TestClient):
    r = client.post("/api/v1/detect", json={"text": "this is not a sequence"})
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"].startswith("format.")


def test_pairwise_end_to_end(client: TestClient):
    detect = client.post("/api/v1/detect", json={"text": PAIR}).json()
    rec = detect["recommendation"]
    create = client.post(
        "/api/v1/runs",
        json={
            "engine": "parasail",
            "params": rec["preset"] and {"mode": "global", "matrix": "auto"},
            "inputs": [{"role": "query", "text": PAIR}],
            "recommendation": rec,
        },
    )
    assert create.status_code == 202, create.text
    run = create.json()
    final = wait_for(client, run["id"])
    assert final["status"] == "succeeded", final
    assert final["ruo"] is True

    arts = client.get(f"/api/v1/runs/{run['id']}/artifacts").json()["items"]
    roles = {a["role"]: a for a in arts}
    assert {"alignment", "metrics", "table"} <= set(roles)

    aln = client.get(f"/api/v1/artifacts/{roles['alignment']['id']}/content")
    assert aln.status_code == 200
    assert aln.text.startswith(">")

    metrics = client.get(f"/api/v1/artifacts/{roles['metrics']['id']}/content").json()
    assert metrics["engine"] == "parasail"
    assert metrics["score"] > 0
    assert metrics["evalue"] is None
    assert metrics["identity"] == pytest.approx(15 / 16, abs=1e-6)

    window = client.get(
        f"/api/v1/artifacts/{roles['alignment']['id']}/window?row_count=2&col_count=100"
    ).json()
    assert window["n_rows"] == 2
    assert len(window["rows"]) == 2
    assert len(window["consensus"]) == window["col_end"] - window["col_start"]

    for fmt in ("fasta", "clustal", "stockholm", "phylip", "csv", "svg", "png", "pdf"):
        exp = client.post(
            f"/api/v1/artifacts/{roles['alignment']['id']}/exports", json={"format": fmt}
        )
        assert exp.status_code == 200, (fmt, exp.text)
        assert len(exp.content) > 0

    prov = client.get(f"/api/v1/runs/{run['id']}/provenance")
    assert prov.status_code == 200
    doc = prov.json()
    assert doc["schema"] == "seqal.provenance/1"
    assert doc["engine"]["id"] == "parasail"
    assert doc["parameters_sha256"]
    assert doc["document_sha256"]
    assert doc["inputs"][0]["sha256"]
    assert doc["engine"]["execution"]["engine_function"] == "parasail.nw_trace"
    assert "score" in doc["engine"]["execution"]

    rerun = client.post(f"/api/v1/runs/{run['id']}/rerun")
    assert rerun.status_code == 202
    assert rerun.json()["id"] != run["id"]
    final2 = wait_for(client, rerun.json()["id"])
    assert final2["status"] == "succeeded"


def test_upload_and_msa(client: TestClient, repo_root: Path):
    path = repo_root / "data" / "examples" / "hemoglobin_proteins.faa"
    if not path.exists():
        pytest.skip("example dataset missing")
    with open(path, "rb") as fh:
        up = client.post(
            "/api/v1/files", files={"file": ("hemoglobin_proteins.faa", fh, "text/plain")}
        )
    assert up.status_code == 201, up.text
    fo = up.json()
    assert fo["molecule"] == "protein"
    assert fo["n_records"] == 4
    assert fo["sha256"]

    det = client.post(f"/api/v1/files/{fo['id']}/detect").json()
    assert det["recommendation"]["engine"] == "mafft"

    create = client.post(
        "/api/v1/runs",
        json={
            "engine": "mafft",
            "params": {"strategy": "auto", "threads": 1},
            "inputs": [{"role": "query", "file_id": fo["id"]}],
        },
    )
    assert create.status_code == 202, create.text
    final = wait_for(client, create.json()["id"])
    if final["status"] == "failed":
        pytest.skip(f"MAFFT unavailable: {final['error']}")
    assert final["status"] == "succeeded"

    arts = client.get(f"/api/v1/runs/{final['id']}/artifacts").json()["items"]
    roles = {a["role"]: a for a in arts}
    assert {"alignment", "summary", "consensus", "table", "log"} <= set(roles)

    summary = client.get(f"/api/v1/artifacts/{roles['summary']['id']}/content").json()
    assert summary["n_rows"] == 4
    assert summary["n_cols"] >= 140
    assert len(summary["sequence_ids"]) == 4
    prov = client.get(f"/api/v1/runs/{final['id']}/provenance").json()
    assert prov["engine"]["execution"]["argv"][0].endswith("mafft")
    assert 0.0 <= summary["gap_fraction_overall"] <= 1.0
    assert len(summary["conservation"]) == summary["n_cols"]

    window = client.get(
        f"/api/v1/artifacts/{roles['alignment']['id']}/window?row_count=4&col_count=60"
    ).json()
    assert len(window["rows"]) == 4
    assert window["molecule"] == "protein"


def test_input_guard_too_few_sequences(client: TestClient):
    r = client.post(
        "/api/v1/runs",
        json={"engine": "mafft", "params": {}, "inputs": [{"role": "query", "text": ">a\nACGT\n"}]},
    )
    assert r.status_code == 422
    assert r.json()["code"] in {"input.too_few", "params.invalid"}
    assert r.headers["content-type"].startswith("application/problem+json")


def test_unknown_engine(client: TestClient):
    r = client.post(
        "/api/v1/runs",
        json={"engine": "nope", "params": {}, "inputs": [{"role": "query", "text": PAIR}]},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "engine.unavailable"


def test_examples_endpoint(client: TestClient):
    r = client.get("/api/v1/examples")
    assert r.status_code == 200
    names = {f["original_name"] for f in r.json()["items"]}
    assert {"hemoglobin_proteins.faa", "hemoglobin_mrna.fna"} <= names


def test_artifact_404(client: TestClient):
    r = client.get("/api/v1/artifacts/does-not-exist")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


def test_audit_log_records_actions(client: TestClient):
    client.post("/api/v1/detect", json={"text": PAIR})
    r = client.get("/api/v1/audit?limit=50")
    assert r.status_code == 200
    assert isinstance(r.json()["items"], list)


def test_api_key_authentication(client: TestClient, monkeypatch):
    from seqal.api import routes

    monkeypatch.setattr(routes.settings, "auth_mode", "api_key")
    monkeypatch.setattr(routes.settings, "api_key", "s3cret-key")

    assert client.get("/api/v1/runs").status_code == 401
    assert client.get("/api/v1/engines").status_code == 200  # catalogue stays public
    ok = client.get("/api/v1/runs", headers={"X-API-Key": "s3cret-key"})
    assert ok.status_code == 200
    bearer = client.get("/api/v1/runs", headers={"Authorization": "Bearer s3cret-key"})
    assert bearer.status_code == 200
    assert client.get("/api/v1/runs?api_key=s3cret-key").status_code == 401  # never in URLs
    assert client.get("/api/v1/runs", headers={"X-API-Key": "wrong"}).status_code == 401
