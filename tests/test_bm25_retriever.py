"""Retrieval tests on small public-schema examples."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "retrieval"))
import bm25_retriever as bm


def record(n):
    return {
        "record_id": str(n), "source_id": f"model-{n % 3}.ifc",
        "taxonomy_id": f"Cell {n % 5 + 1}.1", "question": f"Select item {n}",
        "reference_program": f"print({n})",
    }


def test_guid_tokenization():
    guid = "2S7nIm7pvBthAHaPVMoDpD"
    assert bm.tokens("Wall_Property " + guid + "?") == ["wall", "property", "ifcguid"]
    assert bm.tokens("prefix" + guid) == ["prefix" + guid.lower()]
    assert bm.tokens("école_42") == ["école", "42"]


def test_deterministic_static_five():
    train = [record(i) for i in range(25)]
    queries = [record(25), record(26)]
    outputs = list(bm.retrieve(train, queries, bm.MODES[:1]))
    assert outputs == list(bm.retrieve(train, queries, bm.MODES[:1]))
    assert [n["record_id"] for n in outputs[0]["neighbors"]] == [n["record_id"] for n in outputs[1]["neighbors"]]
    assert {bm.family(train[n["train_index"]]) for n in outputs[0]["neighbors"]} == set("12345")


def test_cross_source_and_invalid_python():
    train = [record(i) for i in range(25)]
    train[1]["reference_program"] = "print(1"
    train[2]["reference_program"] = "# comment only"
    result, = bm.retrieve(train, [record(26)], bm.MODES[3:])
    assert len(result["neighbors"]) == 5
    for item in result["neighbors"]:
        row = train[item["train_index"]]
        assert not item["same_source"] and row["source_id"] != record(26)["source_id"]
        assert item["train_index"] not in {1, 2}


@pytest.mark.parametrize("collision", ["id", "question", "program", "neighbor"])
def test_zero_overlap_audit(collision):
    target = record(50)
    examples = [record(i) for i in range(3)]
    if collision == "id":
        examples[0]["record_id"] = target["record_id"]
    elif collision == "question":
        examples[0]["question"] = " " + target["question"].upper()
    elif collision == "program":
        for field in ("source_id", "taxonomy_id", "reference_program"):
            examples[0][field] = target[field]
    else:
        examples[0]["question"] = examples[1]["question"]
    with pytest.raises(ValueError, match="Leakage"):
        bm.audit_selection(target, examples, bm.MODES[1])


def test_bm25_ties_and_query_exclusion():
    target = record(50)
    train = [record(i) for i in range(10)]
    train[0]["question"] = target["question"].upper()
    result, = bm.retrieve(train, [target], bm.MODES[1:2])
    assert [n["train_index"] for n in result["neighbors"]] == [1, 2, 3]


def test_jsonl_blank_lines_and_repeated_query_text(tmp_path):
    a, b = record(25), record(26)
    b["question"] = a["question"]
    path = tmp_path / "queries.jsonl"
    path.write_text("\n" + json.dumps(a) + "\n \t\n" + json.dumps(b) + "\n\n", encoding="utf-8")
    train = [record(i) for i in range(25)]
    train[0]["question"] = " " + a["question"].upper()
    rows = list(bm.retrieve(train, bm.read_rows(path), bm.MODES))
    assert len(rows) == 8 and {row["query_record_id"] for row in rows} == {"25", "26"}
    assert all(n["record_id"] != train[0]["record_id"] for row in rows for n in row["neighbors"])


def test_static_uses_alternative_when_later_family_has_one_eligible_question():
    train = [record(i) for i in range(6)]
    train[1]["question"] = train[0]["question"]
    query = record(26)
    result, = bm.retrieve(train, [query], bm.MODES[:1])
    assert [n["train_index"] for n in result["neighbors"]] == [5, 1, 2, 3, 4]
