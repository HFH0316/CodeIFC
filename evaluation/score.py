"""Score candidate programs against the canonical CodeIFC benchmark or a verified IFC subset."""
import argparse
from collections import Counter
import json
import multiprocessing
from pathlib import Path
import re
import sys

import evaluator_fixed as legacy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sources"))
from download_public_ifcs import CONFLICT, PRIVATE, read_manifest, safe_name, sha256_file


BENCHMARK_SHA256 = "d23090e316aa79584d1f721d065c8b881e2f8b86b478bdaae6be25be65940b8e"
SECURITY_NOTE = "Executed via Python exec; run in an isolated container."
DENOMINATORS = {"public_32": 410, "public_35": 422, "full": 1250}


def read_jsonl(path):
    rows = []
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"Invalid JSON at line {number}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Expected object at line {number}")
            rows.append(row)
    return rows


def index_unique(rows):
    indexed = {}
    for row in rows:
        key = row.get("record_id")
        if not isinstance(key, str) or not key:
            raise ValueError("Missing record_id")
        if key in indexed:
            raise ValueError(f"Duplicate record_id: {key}")
        indexed[key] = row
    return indexed


def model_input(record):
    """The model sees the question alone. Keep record_id outside its prompt."""
    if not isinstance(record.get("question"), str):
        raise ValueError("Missing question")
    return {"question": record["question"]}


def verify_artifacts(benchmark, ifc_dir, subset, private_hashes=None):
    if sha256_file(benchmark) != BENCHMARK_SHA256:
        raise ValueError("Benchmark SHA-256 differs from the canonical release")
    verified = {}
    manifest = read_manifest()
    if subset == "full":
        expected_names = {row["source_id"] for row in manifest if row["source_availability"] == PRIVATE}
        if not isinstance(private_hashes, dict) or private_hashes.keys() != expected_names:
            raise ValueError("Full scope requires an independent private checksum for every restricted source")
        if not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in private_hashes.values()):
            raise ValueError("Invalid private SHA-256")
    for row in manifest:
        status = row["source_availability"]
        if status == PRIVATE and subset != "full":
            continue
        if status == CONFLICT and subset == "public_32":
            continue
        name = safe_name(row["source_id"])
        path = ifc_dir / name
        if not path.is_file():
            if subset == "available":
                continue
            raise FileNotFoundError(f"Required IFC missing: {name}")
        actual = sha256_file(path)
        expected = private_hashes[name] if status == PRIVATE else row["sha256"]
        if actual != expected:
            if subset == "available":
                print(f"Skipped {name}: SHA-256 mismatch", file=sys.stderr)
                continue
            raise ValueError(f"Incorrect IFC SHA-256: {name}")
        verified[name] = actual
    if not verified:
        raise ValueError("No matching public IFCs found")
    return verified


def make_tasks(records, candidates):
    refs, submissions = index_unique(records), index_unique(candidates)
    if refs.keys() != submissions.keys():
        raise ValueError("Candidate keys must match all selected benchmark records")
    tasks = []
    for key, row in refs.items():
        program = submissions[key].get("candidate_program")
        if not isinstance(program, str):
            raise ValueError("candidate_program must be a string")
        tasks.append({
            "record_id": key,
            "id": row["source_record_id"],
            "source_file": safe_name(row["source_id"]),
            "taxonomy_id": row["taxonomy_id"],
            "gt_code": row["reference_program"],
            "llm_code": program,
        })
    return tasks


def summarize(rows, expected_ids):
    if index_unique(rows).keys() != set(expected_ids):
        raise ValueError("Result records do not cover the required keys")
    n = len(expected_ids)
    if not n:
        raise ValueError("Empty denominator")
    counts = Counter()
    for row in rows:
        passed = bool(row.get("normalized_pass", row.get("is_pass", False)))
        completed = bool(row.get("llm_success", False))
        if passed and not completed:
            raise ValueError("Pass without observed candidate completion")
        outcome = "pass" if passed else "executable_but_wrong" if completed else "crash"
        counts[outcome] += 1
        counts["strict_pass"] += bool(row.get("strict_pass", False))
        counts["missing_worker"] += row.get("compare_method") == "process_crashed"
        counts["reported_gt_failure"] += row.get("compare_method") == "gt_failed"
    return {
        "denominator": n,
        **{key: counts[key] for key in ("pass", "executable_but_wrong", "crash", "strict_pass", "missing_worker", "reported_gt_failure")},
        "normalized_pass_rate": counts["pass"] / n,
        "strict_pass_rate": counts["strict_pass"] / n,
    }


def run(tasks, ifc_dir, out, timeout=10):
    out.mkdir(parents=True, exist_ok=False)
    inp = out / "execution_input.jsonl"
    with inp.open("w", encoding="utf-8") as stream:
        for task in tasks:
            stream.write(json.dumps(task, ensure_ascii=False) + "\n")
    legacy.evaluate_one_file(
        input_path=inp, ifc_dir=ifc_dir, output_path=out / "results.jsonl",
        stats_path=out / "legacy_summary_NOT_PAPER_DENOMINATOR.txt",
        errors_slim_path=out / "errors.jsonl", error_summary_path=out / "errors.txt",
        gt_validation_path=out / "gt_failures.txt", repair_mode="none",
        timeout_seconds=timeout, max_output_chars=10000, list_mode="set",
    )
    rows = read_jsonl(out / "results.jsonl")
    return rows, summarize(rows, [task["record_id"] for task in tasks])


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=SECURITY_NOTE)
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--subset", choices=("public_32", "public_35", "available", "full"), default="public_32")
    parser.add_argument("--ifc-dir", required=True, type=Path)
    parser.add_argument("--private-checksums", type=Path, help="Full scope requires an independently held JSON object mapping the 16 anonymous private filenames to SHA-256")
    parser.add_argument("--output", required=True, type=Path, help="A new directory for this run")
    parser.add_argument("--timeout", type=int, default=10)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--candidates", type=Path, help="JSONL keyed by record_id with candidate_program")
    group.add_argument("--reference-baseline", action="store_true", help="Run a reference-against-reference smoke test")
    parser.add_argument("--generation-config", help="Identify the model and generation configuration")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    if args.candidates and not args.generation_config:
        parser.error("--candidates requires --generation-config")
    print(SECURITY_NOTE, file=sys.stderr, flush=True)
    if (args.subset == "full") != (args.private_checksums is not None):
        parser.error("--private-checksums is required for full scope and only accepted with --subset full")
    private_hashes = json.loads(args.private_checksums.read_text(encoding="utf-8")) if args.private_checksums else None
    hashes = verify_artifacts(args.benchmark, args.ifc_dir, args.subset, private_hashes)
    records = read_jsonl(args.benchmark)
    all_ids = index_unique(records).keys()
    if len(all_ids) != 1250:
        raise ValueError("Canonical benchmark requires 1,250 records")
    selected = [row for row in records if row["source_id"] in hashes]
    if len(selected) != DENOMINATORS.get(args.subset, len(selected)) or not selected:
        raise ValueError("Unexpected subset denominator")
    if args.reference_baseline:
        candidates = [{"record_id": row["record_id"], "candidate_program": row["reference_program"]} for row in selected]
    else:
        candidates = read_jsonl(args.candidates)
        indexed = index_unique(candidates)
        if indexed.keys() == all_ids:
            candidates = [indexed[row["record_id"]] for row in selected]
    tasks = make_tasks(selected, candidates)
    _, report = run(tasks, args.ifc_dir, args.output, args.timeout)
    report.update({
        "evaluation_scope": args.subset,
        "evaluated_records": len(selected),
        "canonical_benchmark_records": 1250,
        "comparable_to_paper_full_1250": args.subset == "full" and not args.reference_baseline,
        "comparison_basis": "The full benchmark denominator supports protocol-level comparison. Generation configurations and historical IFC byte identity are separate.",
        "security_note": SECURITY_NOTE,
        "generation_config": "reference-against-reference smoke test" if args.reference_baseline else args.generation_config,
        "benchmark_sha256": BENCHMARK_SHA256,
        "candidates_sha256": None if args.reference_baseline else sha256_file(args.candidates),
        "evaluator_sha256": sha256_file(Path(legacy.__file__)),
        "current_ifc_hashes": hashes,
        "private_ifc_note": "Full scope requires separate holder-supplied checksums for the restricted inputs.",
        "historical_ifc_identity_verified": False,
        "timeout_seconds": args.timeout, "list_mode": "set", "repair_mode": "none", "max_output_chars": 10000,
    })
    content = json.dumps(report, indent=2)
    (args.output / "summary.json").write_text(content + "\n", encoding="utf-8")
    print(content)


if __name__ == "__main__":
    multiprocessing.set_start_method("spawn", force=True)
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
