from __future__ import annotations

from seqal.provenance import build_provenance, canonical_json, sha256_text, write_provenance


def sample(**overrides):
    kwargs = dict(
        run_id="run-1",
        status="succeeded",
        engine_id="parasail",
        engine_version="1.3.4",
        engine_meta={"executable": None},
        params={"mode": "global", "gap_open": 5},
        inputs=[{"role": "query", "sha256": "abc"}],
        outputs=[{"role": "alignment", "sha256": "def"}],
        recommendation={"engine": "parasail"},
        override_reason=None,
        timing={"created": "2026-01-01T00:00:00Z"},
    )
    kwargs.update(overrides)
    return build_provenance(**kwargs)


def test_provenance_schema_and_ruo():
    doc = sample()
    assert doc["schema"] == "seqal.provenance/1"
    assert doc["ruo"] is True
    assert doc["engine"]["id"] == "parasail"
    assert doc["parameters_sha256"] == sha256_text(canonical_json(doc["parameters"]))
    assert doc["executor"]["kind"]


def test_parameter_hash_is_order_independent():
    a = sample(params={"mode": "global", "gap_open": 5})
    b = sample(params={"gap_open": 5, "mode": "global"})
    assert a["parameters_sha256"] == b["parameters_sha256"]


def test_parameter_hash_changes_with_parameters():
    a = sample(params={"gap_open": 5})
    b = sample(params={"gap_open": 6})
    assert a["parameters_sha256"] != b["parameters_sha256"]


def test_document_hash_is_stable(tmp_path):
    doc = sample()
    p1, h1 = write_provenance(tmp_path, doc)
    assert p1.exists()
    _, h2 = write_provenance(tmp_path, doc)
    assert h1 == h2


def test_override_reason_recorded():
    doc = sample(override_reason="cross-check")
    assert doc["override_reason"] == "cross-check"
