"""Offline checks for public IFC acquisition and scoring subsets."""
from contextlib import ExitStack
import io
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
import score
import download_public_ifcs as fetch


@pytest.mark.parametrize("mode,totals", [
    ("sample", (1, 8)),
    ("default", (32, 410)),
    ("include_wbdg", (35, 422)),
])
def test_acquisition_modes(mode, totals):
    selected = fetch.select_models(fetch.read_manifest(), mode)
    assert (len(selected), sum(row["benchmark_records"] for row in selected)) == totals


def test_download_integrity_and_retry(tmp_path):
    payload = b"Fixture payload"
    row = {"source_id": "test.ifc", "size_bytes": len(payload),
           "sha256": fetch.hashlib.sha256(payload).hexdigest(), "download_url": "test-fixture"}
    with patch.object(fetch, "urlopen", return_value=io.BytesIO(b"wrong")), pytest.raises(ValueError):
        fetch.download_model(row, tmp_path)
    assert not list(tmp_path.iterdir())
    with patch.object(fetch, "urlopen", return_value=io.BytesIO(payload)):
        fetch.download_model(row, tmp_path)
    with patch.object(fetch, "urlopen", side_effect=AssertionError("unexpected download")):
        fetch.download_model(row, tmp_path)
    assert (tmp_path / "test.ifc").read_bytes() == payload


def test_scope_membership(tmp_path):
    benchmark = tmp_path / "benchmark.jsonl"
    benchmark.write_text("{}\n")
    manifest = []
    for name, status in [("a", fetch.CLEAR), ("b", fetch.CONFLICT), ("c", fetch.PRIVATE)]:
        path = tmp_path / (name + ".ifc")
        path.write_text("fixture")
        manifest.append({"source_id": path.name, "source_availability": status,
                         "sha256": None if status == fetch.PRIVATE else score.sha256_file(path)})
    with ExitStack() as stack:
        stack.enter_context(patch.object(score, "read_manifest", return_value=manifest))
        stack.enter_context(patch.object(score, "BENCHMARK_SHA256", score.sha256_file(benchmark)))
        assert set(score.verify_artifacts(benchmark, tmp_path, "public_32")) == {"a.ifc"}
        assert set(score.verify_artifacts(benchmark, tmp_path, "public_35")) == {"a.ifc", "b.ifc"}
        with pytest.raises(ValueError, match="private checksum"):
            score.verify_artifacts(benchmark, tmp_path, "full")
        hashes = {"c.ifc": score.sha256_file(tmp_path / "c.ifc")}
        assert set(score.verify_artifacts(benchmark, tmp_path, "full", hashes)) == {"a.ifc", "b.ifc", "c.ifc"}
        with pytest.raises(ValueError, match="Incorrect IFC SHA-256"):
            score.verify_artifacts(benchmark, tmp_path, "full", {"c.ifc": "0" * 64})
        (tmp_path / "b.ifc").write_text("changed")
        assert set(score.verify_artifacts(benchmark, tmp_path, "available")) == {"a.ifc"}
        with pytest.raises(ValueError, match="Incorrect IFC SHA-256"):
            score.verify_artifacts(benchmark, tmp_path, "public_35")
        (tmp_path / "b.ifc").unlink()
        with pytest.raises(FileNotFoundError):
            score.verify_artifacts(benchmark, tmp_path, "public_35")
