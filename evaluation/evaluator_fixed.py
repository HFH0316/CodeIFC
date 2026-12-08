# -*- coding: utf-8 -*-
"""Historical evaluator implementation; use score.py for the paper denominator."""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import json
import math
import multiprocessing
import os
import queue
import re
import signal
import sys
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple


try:
    from tqdm import tqdm
except Exception:
    tqdm = None


# ============================================================
# Code preparation
# ============================================================

def strip_markdown_fence(code: str) -> str:
    """
    Remove markdown code fence only.
    This does not change Python logic.
    """
    if not code:
        return ""

    text = str(code).strip()

    m = re.search(r"```python\s*\n(.*?)\n```", text, flags=re.S)
    if m:
        return m.group(1).strip()

    m = re.search(r"```\s*\n(.*?)\n```", text, flags=re.S)
    if m:
        return m.group(1).strip()

    if text.startswith("```python"):
        return text[len("```python"):].strip().rstrip("`").strip()

    if text.startswith("```"):
        return text[len("```"):].strip().rstrip("`").strip()

    return text


def safety_patch_only(code: str) -> str:
    """
    Safety patch only.
    This blocks model-generated exit calls.
    It does not repair syntax or BIM / IFC logic.
    """
    if not code:
        return ""

    code = code.replace("sys.exit(", "pass # sys.exit(")
    code = code.replace("os._exit(", "pass # os._exit(")
    code = re.sub(r"\bexit\(\)", "pass # exit()", code)
    code = re.sub(r"\bquit\(\)", "pass # quit()", code)
    return code


def conservative_syntax_repair(code: str, max_rounds: int = 8) -> Tuple[str, List[str]]:
    """
    Conservative syntax repair for LLM code only.

    Allowed:
    - Remove one trailing ')' or ']' from the SyntaxError line.
    - Only when SyntaxError explicitly indicates unmatched / unopened closing bracket.
    - Revert to original if final code still cannot ast.parse.

    Not allowed:
    - Add import
    - Add load_model
    - Change API
    - Change property traversal
    - Change relationship traversal
    - Change print logic
    """
    repair_log: List[str] = []
    original = code
    current = code

    try:
        ast.parse(current)
        return current, repair_log
    except SyntaxError:
        pass

    for _ in range(max_rounds):
        try:
            ast.parse(current)
            return current, repair_log
        except SyntaxError as e:
            msg = str(e).lower()

            if e.lineno is None:
                break

            lines = current.splitlines()
            idx = e.lineno - 1

            if idx < 0 or idx >= len(lines):
                break

            line = lines[idx]
            stripped = line.rstrip()

            can_remove_paren = (
                "unmatched ')'" in msg
                or "was never opened" in msg
                or "closing parenthesis ')'" in msg
            ) and stripped.endswith(")")

            can_remove_bracket = (
                "unmatched ']'" in msg
                or "closing parenthesis ']'" in msg
            ) and stripped.endswith("]")

            if can_remove_paren:
                lines[idx] = line[:len(line) - len(stripped)] + stripped[:-1]
                current = "\n".join(lines)
                repair_log.append(f"Removed trailing ')' at line {e.lineno}")
                continue

            if can_remove_bracket:
                lines[idx] = line[:len(line) - len(stripped)] + stripped[:-1]
                current = "\n".join(lines)
                repair_log.append(f"Removed trailing ']' at line {e.lineno}")
                continue

            break

    try:
        ast.parse(current)
        return current, repair_log
    except SyntaxError:
        return original, repair_log + ["Repair failed; reverted to original code."]


def prepare_code_for_execution(
    code: str,
    is_gt: bool,
    repair_mode: str,
) -> Tuple[str, List[str]]:
    """
    GT:
      - strip markdown fence only
      - no syntax repair
      - no safety patch

    LLM:
      - strip markdown fence
      - safety patch
      - optional conservative syntax repair
    """
    repair_log: List[str] = []

    code = strip_markdown_fence(code)

    if is_gt:
        return code, repair_log

    code = safety_patch_only(code)

    if repair_mode == "none":
        return code, repair_log

    if repair_mode == "conservative":
        repaired, logs = conservative_syntax_repair(code)
        repair_log.extend(logs)
        return repaired, repair_log

    raise ValueError(f"Unknown repair_mode: {repair_mode}")


# ============================================================
# Output normalization and comparison
# ============================================================

_GLOBAL_ID_RE = re.compile(r"'([0-9A-Za-z_$]{8,})'")
_IFC_REPR_GLOBAL_ID_RE = re.compile(r"Ifc[A-Za-z0-9_]*\('([^']+)'")
_TRUNCATED_LIST_RE = re.compile(
    r"^\s*(?P<prefix>\[.*?),\s*\.\.\.\s*and\s*(?P<more>\d+)\s+more\s+items\]+?\s*$",
    flags=re.S,
)


def strip_output(s: Any) -> str:
    if s is None:
        return ""
    return str(s).strip()


def normalize_scalar_text(s: str) -> str:
    return strip_output(s).strip().strip('"').strip("'")


def parse_bool(s: str) -> Any:
    t = normalize_scalar_text(s).lower()
    if t == "true":
        return True
    if t == "false":
        return False
    return None


def parse_number(s: str) -> Any:
    t = normalize_scalar_text(s)
    try:
        if re.fullmatch(r"[-+]?\d+", t):
            return int(t)

        if (
            re.fullmatch(r"[-+]?\d*\.\d+(e[-+]?\d+)?", t, flags=re.I)
            or re.fullmatch(r"[-+]?\d+e[-+]?\d+", t, flags=re.I)
        ):
            return float(t)

    except Exception:
        return None

    return None


def parse_literal(s: str) -> Any:
    try:
        return ast.literal_eval(strip_output(s))
    except Exception:
        return None


def extract_global_ids_from_ifc_repr(s: str) -> List[str]:
    """
    Extract GlobalIds from IfcOpenShell repr.

    Preferred:
      #123=IfcWall('2abc...', ...)
      -> 2abc...

    Fallback:
      quoted GlobalId-like tokens
    """
    raw = s or ""

    ids = _IFC_REPR_GLOBAL_ID_RE.findall(raw)
    if ids:
        return ids

    # Fallback for Python list of quoted GlobalIds.
    return _GLOBAL_ID_RE.findall(raw)


def parse_truncated_list_output(s: str) -> Dict[str, Any] | None:
    """
    Parse output like:
      ['a', 'b', 'c', 'd', 'e', ... and 2 more items]

    This is not valid Python literal, but it encodes:
      prefix_items = first listed items
      total_count = len(prefix_items) + more_count

    Returns:
      {
        "prefix_items": [...],
        "prefix_set": set(...),
        "prefix_count": int,
        "more_count": int,
        "total_count": int
      }
    """
    raw = strip_output(s)
    m = _TRUNCATED_LIST_RE.match(raw)
    if not m:
        return None

    prefix_text = m.group("prefix").strip()
    more_count = int(m.group("more"))

    # Reconstruct a valid Python list by adding the closing bracket.
    prefix_literal_text = prefix_text + "]"

    prefix_items = None

    try:
        parsed = ast.literal_eval(prefix_literal_text)
        if isinstance(parsed, (list, tuple, set)):
            prefix_items = [str(x) for x in list(parsed)]
    except Exception:
        prefix_items = None

    # Fallback: extract quoted GlobalIds from prefix.
    if prefix_items is None:
        prefix_items = extract_global_ids_from_ifc_repr(prefix_literal_text)

    if prefix_items is None:
        return None

    prefix_set = set(str(x) for x in prefix_items)

    return {
        "prefix_items": prefix_items,
        "prefix_set": prefix_set,
        "prefix_count": len(prefix_items),
        "more_count": more_count,
        "total_count": len(prefix_items) + more_count,
    }


def normalize_to_comparable(s: str) -> Dict[str, Any]:
    raw = strip_output(s)

    bool_val = parse_bool(raw)
    num_val = parse_number(raw)
    lit_val = parse_literal(raw)
    truncated_val = parse_truncated_list_output(raw)

    list_val = None
    set_val = None

    if isinstance(lit_val, (list, tuple, set)):
        list_val = [str(x) for x in list(lit_val)]
        try:
            set_val = set(list_val)
        except Exception:
            set_val = None

    # Multi-line plain output can represent a list of IDs.
    if "\n" in raw and set_val is None:
        lines = [x.strip() for x in raw.splitlines() if x.strip()]
        if len(lines) > 1:
            list_val = lines
            set_val = set(lines)

    # IfcOpenShell repr or object list.
    ifc_ids = extract_global_ids_from_ifc_repr(raw)
    if ifc_ids:
        # If literal list already parsed as pure GlobalId list, keep it.
        # Otherwise use IFC repr IDs.
        if list_val is None:
            list_val = [str(x) for x in ifc_ids]
        if set_val is None:
            set_val = set(str(x) for x in ifc_ids)

    # Truncated GT / LLM output.
    if truncated_val is not None:
        # For truncated outputs, we only know prefix + total length.
        # Do not assign set_val as complete set; keep it separate.
        pass

    return {
        "raw": raw,
        "scalar_text": normalize_scalar_text(raw),
        "bool": bool_val,
        "number": num_val,
        "literal": lit_val,
        "list": list_val,
        "set": set_val,
        "ifc_ids": ifc_ids,
        "truncated": truncated_val,
    }


def compare_truncated_to_full(truncated: Dict[str, Any], full: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Compare truncated list output to full list output.

    Case:
      GT:  ['a', 'b', 'c', 'd', 'e', ... and 2 more items]
      LLM: ['a', 'b', 'c', 'd', 'e', 'f', 'g']

    Pass condition:
      - all prefix items are present in LLM full set
      - full set/list size equals prefix_count + more_count

    This is intentionally stricter than substring matching.
    """
    if truncated is None:
        return False, "truncated_missing"

    full_set = full.get("set")
    full_list = full.get("list")

    if full_set is None and full_list is not None:
        full_set = set(str(x) for x in full_list)

    if full_set is None:
        return False, "truncated_full_not_list_like"

    prefix_set = truncated["prefix_set"]
    expected_total = truncated["total_count"]

    actual_total = None
    if full_list is not None:
        actual_total = len(full_list)
    elif full_set is not None:
        actual_total = len(full_set)

    if not prefix_set.issubset(full_set):
        return False, "truncated_prefix_not_subset"

    if actual_total != expected_total:
        return False, "truncated_total_count_mismatch"

    return True, "truncated_prefix_plus_count"


def compare_truncated_to_truncated(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Compare two truncated list outputs.

    Pass condition:
      - same total count
      - same visible prefix set
    """
    if a is None or b is None:
        return False, "truncated_missing"

    if a["total_count"] != b["total_count"]:
        return False, "truncated_total_count_mismatch"

    if a["prefix_set"] != b["prefix_set"]:
        return False, "truncated_prefix_set_mismatch"

    return True, "truncated_to_truncated"


def compare_outputs(
    gt_out: str,
    llm_out: str,
    taxonomy_id: str = "",
    list_mode: str = "set",
) -> Tuple[bool, str]:
    """
    Type-aware comparison.

    list_mode:
    - set: list-like outputs are compared as sets.
    - ordered: list-like outputs must preserve order.

    Important:
    - No substring pass.
    - Truncated list outputs are handled by prefix + total count.
    """
    gt = normalize_to_comparable(gt_out)
    llm = normalize_to_comparable(llm_out)

    # 1. Exact raw match.
    if gt["raw"] == llm["raw"]:
        return True, "exact_raw"

    # 2. Scalar string match, case-SENSITIVE (MED-1 fix: IFC names are
    #    case-sensitive; casefold only matched bools below, not arbitrary strings).
    if gt["scalar_text"] == llm["scalar_text"]:
        return True, "exact_scalar"

    # 3. Bool.
    if gt["bool"] is not None and llm["bool"] is not None:
        return gt["bool"] == llm["bool"], "bool"

    # 4. Number.
    if gt["number"] is not None and llm["number"] is not None:
        a, b = gt["number"], llm["number"]
        if isinstance(a, float) or isinstance(b, float):
            return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-6), "number_float"
        return a == b, "number_int"

    # 5. Truncated list logic.
    gt_trunc = gt.get("truncated")
    llm_trunc = llm.get("truncated")

    if gt_trunc is not None and llm_trunc is not None:
        return compare_truncated_to_truncated(gt_trunc, llm_trunc)

    if gt_trunc is not None and llm_trunc is None:
        return compare_truncated_to_full(gt_trunc, llm)

    if gt_trunc is None and llm_trunc is not None:
        return compare_truncated_to_full(llm_trunc, gt)

    # 6. Literal exact equality (HIGH-1 fix: require type-compatible equality;
    #    bool is a subclass of int, so 1 == True previously passed).
    if gt["literal"] is not None and llm["literal"] is not None:
        if type(gt["literal"]) == type(llm["literal"]) and gt["literal"] == llm["literal"]:
            return True, "literal_exact"

    # 7. Ordered list equality.
    if list_mode == "ordered":
        if gt["list"] is not None and llm["list"] is not None:
            return [str(x) for x in gt["list"]] == [str(x) for x in llm["list"]], "list_ordered"

    # 8. Set equality (MED-2 fix: a 1-element GT list vs a bare scalar
    #    GlobalId-like value are semantically the same answer).
    if list_mode == "set":
        gt_set = gt["set"]
        llm_set = llm["set"]
        if gt_set is not None and llm_set is not None:
            return gt_set == llm_set, "set_of_items"
        # One side is a list, the other a bare scalar that looks like a
        # GlobalId (>= 8 alnum chars) — treat scalar as a 1-element set.
        if gt_set is not None and llm_set is None:
            scalar = strip_output(llm_out)
            if _GLOBAL_ID_RE.fullmatch(scalar) or re.fullmatch(r"[0-9A-Za-z_$]{8,}", scalar):
                if gt_set == {scalar}:
                    return True, "set_single_item"
        if llm_set is not None and gt_set is None:
            scalar = strip_output(gt_out)
            if _GLOBAL_ID_RE.fullmatch(scalar) or re.fullmatch(r"[0-9A-Za-z_$]{8,}", scalar):
                if llm_set == {scalar}:
                    return True, "set_single_item"

    return False, "no_match"


# ============================================================
# Worker
# ============================================================

def _worker_process(
    ifc_path: str,
    tasks_subset: List[Dict[str, Any]],
    result_queue: multiprocessing.Queue,
    repair_mode: str,
    timeout_seconds: int,
    max_output_chars: int,
    list_mode: str,
):
    """
    Fast worker:
    - One process handles a consecutive task subset for one IFC file.
    - IFC model is loaded once.
    - Each GT / LLM code snippet resets bim_utils.model to global_model.
    """
    import ifcopenshell
    import bim_utils

    import io
    import contextlib
    import signal

    class TimeoutException(BaseException):
        pass

    def handler(signum, frame):
        raise TimeoutException("Timeout")

    try:
        global_model = ifcopenshell.open(ifc_path)
    except BaseException:
        return

    def run_single_code(code_str: str, is_gt: bool) -> Tuple[bool, str, str, List[str]]:
        if not code_str:
            return False, "", "SyntaxError: No valid code.", []

        code_str, repair_log = prepare_code_for_execution(
            code=code_str,
            is_gt=is_gt,
            repair_mode="none" if is_gt else repair_mode,
        )

        f = io.StringIO()
        err_msg = ""
        succ = False

        # Reset BIM runtime before every snippet.
        bim_utils.model = global_model
        bim_utils.load_model = lambda filepath: None

        namespace = {
            "__name__": "__main__",
            "ifcopenshell": ifcopenshell,
            "bim_utils": bim_utils,
        }

        try:
            signal.signal(signal.SIGALRM, handler)
            signal.alarm(timeout_seconds)
        except Exception:
            pass

        try:
            with contextlib.redirect_stdout(f):
                exec(code_str, namespace)
            succ = True

        except TimeoutException:
            err_msg = "TimeoutException: Infinite Loop Interrupted by Kernel."

        except Exception:
            err_msg = traceback.format_exc()

        except BaseException as e:
            err_msg = f"BaseException: {type(e).__name__}"

        finally:
            try:
                signal.alarm(0)
            except Exception:
                pass

        out_str = f.getvalue().strip()
        if len(out_str) > max_output_chars:
            # HIGH-2 fix: for list-like outputs that exceed the char cap, do
            # NOT truncate to a form that can no longer be parsed as a list.
            # Instead cap at a much larger bound for list-like content and
            # keep the truncated marker parseable. A raw cap of 10000 chars
            # made byte-perfect large list answers unpassable (task 5.5).
            if out_str.lstrip().startswith("["):
                out_str = out_str[:max(200000, max_output_chars)]
                if len(out_str) > max(200000, max_output_chars):
                    out_str = out_str[: max(200000, max_output_chars)] + "\n...[Output Truncated]..."
            else:
                out_str = out_str[:max_output_chars] + "\n...[Output Truncated]..."

        return succ, out_str, err_msg, repair_log

    for task in tasks_subset:
        gt_succ, gt_out, gt_err, gt_repair_log = run_single_code(
            task.get("gt_code", ""),
            is_gt=True,
        )

        llm_succ, llm_out, llm_err, llm_repair_log = run_single_code(
            task.get("llm_code") or task.get("generated_code") or "",
            is_gt=False,
        )

        strict_pass = False
        normalized_pass = False
        compare_method = "not_executed"

        if gt_succ and llm_succ:
            strict_pass = str(gt_out).strip() == str(llm_out).strip()
            normalized_pass, compare_method = compare_outputs(
                gt_out,
                llm_out,
                task.get("taxonomy_id", "Unknown"),
                list_mode=list_mode,
            )
        elif not gt_succ:
            compare_method = "gt_failed"
        elif not llm_succ:
            compare_method = "llm_failed"

        result_queue.put({
            "gt_success": gt_succ,
            "gt_out": gt_out,
            "gt_err": gt_err,
            "gt_repair_log": gt_repair_log,

            "llm_success": llm_succ,
            "llm_out": llm_out,
            "llm_err": llm_err,
            "llm_repair_log": llm_repair_log,
            "llm_repaired": bool(llm_repair_log),

            "strict_pass": strict_pass,
            "normalized_pass": normalized_pass,
            "compare_method": compare_method,
        })


# ============================================================
# Evaluation
# ============================================================

def load_grouped_tasks(input_path: Path) -> Dict[str, List[Dict[str, Any]]]:
    grouped_tasks = defaultdict(list)

    with input_path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            if not line.strip():
                continue

            try:
                data = json.loads(line)
            except Exception:
                continue

            source_file = data.get("source_file") or data.get("ifc_file") or data.get("file")
            grouped_tasks[source_file].append(data)

    return dict(grouped_tasks)


def iter_with_progress(items, desc: str):
    if tqdm is not None:
        return tqdm(items, desc=desc)
    return items


def short_error(err: str, max_chars: int = 1500) -> str:
    err = (err or "").strip()
    if len(err) > max_chars:
        return err[:max_chars] + "\n...[Error Truncated]..."
    return err


def update_stats(
    task_stats: Dict[str, Dict[str, int]],
    tid: str,
    is_valid_gt: bool,
    is_pass: bool,
    strict_pass: bool,
    llm_success: bool,
    llm_repaired: bool,
):
    if tid not in task_stats:
        task_stats[tid] = {
            "total": 0,
            "valid_gt": 0,
            "pass": 0,
            "strict_pass": 0,
            "crash": 0,
            "gt_fail": 0,
            "repaired": 0,
        }

    s = task_stats[tid]
    s["total"] += 1

    if is_valid_gt:
        s["valid_gt"] += 1
    else:
        s["gt_fail"] += 1

    if is_pass:
        s["pass"] += 1

    if strict_pass:
        s["strict_pass"] += 1

    if is_valid_gt and not llm_success:
        s["crash"] += 1

    if llm_repaired:
        s["repaired"] += 1


def build_summary(task_stats: Dict[str, Dict[str, int]], title: str) -> str:
    overall = {
        "total": 0,
        "valid_gt": 0,
        "pass": 0,
        "strict_pass": 0,
        "crash": 0,
        "gt_fail": 0,
        "repaired": 0,
    }

    for s in task_stats.values():
        for k in overall:
            overall[k] += s.get(k, 0)

    denom = overall["valid_gt"] if overall["valid_gt"] else overall["total"]

    lines = []
    lines.append("")
    lines.append("=" * 80)
    lines.append(title)
    lines.append("=" * 80)
    lines.append(f"Total samples:          {overall['total']}")
    lines.append(f"Valid GT samples:       {overall['valid_gt']}")
    lines.append(f"GT failed samples:      {overall['gt_fail']}")

    if denom:
        lines.append(
            f"Normalized Pass@1:      {overall['pass'] / denom * 100:.2f}% "
            f"({overall['pass']}/{denom})"
        )
        lines.append(
            f"Strict Pass@1:          {overall['strict_pass'] / denom * 100:.2f}% "
            f"({overall['strict_pass']}/{denom})"
        )
        lines.append(
            f"LLM crash rate:         {overall['crash'] / denom * 100:.2f}% "
            f"({overall['crash']}/{denom})"
        )
    else:
        lines.append("Normalized Pass@1:      N/A")
        lines.append("Strict Pass@1:          N/A")
        lines.append("LLM crash rate:         N/A")

    lines.append(f"LLM repaired samples:   {overall['repaired']}")
    lines.append("")
    lines.append("Per-task results:")

    def sort_key(x):
        parts = re.split(r"(\d+)", str(x))
        return [int(p) if p.isdigit() else p for p in parts]

    for tid in sorted(task_stats.keys(), key=sort_key):
        s = task_stats[tid]
        denom = s["valid_gt"] if s["valid_gt"] else s["total"]

        pass_rate = s["pass"] / denom * 100 if denom else 0.0
        strict_rate = s["strict_pass"] / denom * 100 if denom else 0.0
        crash_rate = s["crash"] / denom * 100 if denom else 0.0
        gt_fail_rate = s["gt_fail"] / s["total"] * 100 if s["total"] else 0.0

        lines.append(
            f"Task {tid:<6} | "
            f"Total: {s['total']:<4} | "
            f"ValidGT: {s['valid_gt']:<4} | "
            f"Pass@1: {pass_rate:6.2f}% | "
            f"Strict: {strict_rate:6.2f}% | "
            f"Crash: {crash_rate:6.2f}% | "
            f"GTFail: {gt_fail_rate:6.2f}% | "
            f"Repaired: {s['repaired']}"
        )

    return "\n".join(lines) + "\n"


def write_error_reports(
    errors_slim_path: Path,
    error_summary_path: Path,
    gt_validation_path: Path,
    failed_rows: List[Dict[str, Any]],
    gt_failed_rows: List[Dict[str, Any]],
):
    errors_slim_path.parent.mkdir(parents=True, exist_ok=True)

    with errors_slim_path.open("w", encoding="utf-8") as f:
        for row in failed_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    compare_counter = Counter(row.get("compare_method", "unknown") for row in failed_rows)
    gt_error_counter = Counter(row.get("gt_error_type", "") for row in failed_rows if not row.get("is_valid_gt"))
    llm_error_counter = Counter(row.get("llm_error_type", "") for row in failed_rows if row.get("is_valid_gt") and not row.get("llm_success"))

    lines = []
    lines.append("=" * 80)
    lines.append("Error Summary")
    lines.append("=" * 80)
    lines.append("")
    lines.append("Compare methods among failed samples:")
    for k, v in compare_counter.most_common():
        lines.append(f"- {k}: {v}")

    lines.append("")
    lines.append("GT error types:")
    for k, v in gt_error_counter.most_common():
        lines.append(f"- {k}: {v}")

    lines.append("")
    lines.append("LLM error types:")
    for k, v in llm_error_counter.most_common():
        lines.append(f"- {k}: {v}")

    lines.append("")
    lines.append("Examples:")
    for row in failed_rows[:30]:
        lines.append("-" * 80)
        lines.append(f"ID: {row.get('id')}")
        lines.append(f"Task: {row.get('taxonomy_id')}")
        lines.append(f"Source: {row.get('source_file')}")
        lines.append(f"Compare: {row.get('compare_method')}")
        lines.append(f"GT: {repr(row.get('gt_output', ''))[:300]}")
        lines.append(f"LLM: {repr(row.get('llm_output', ''))[:300]}")
        err = row.get("llm_error") or row.get("gt_error") or ""
        lines.append(short_error(err, 800))

    error_summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    gt_lines = []
    gt_lines.append("=" * 80)
    gt_lines.append("GT Validation Report")
    gt_lines.append("=" * 80)
    gt_lines.append(f"GT failures: {len(gt_failed_rows)}")
    gt_lines.append("")

    gt_by_task = Counter(row.get("taxonomy_id", "Unknown") for row in gt_failed_rows)
    gt_lines.append("GT failures by task:")
    for k, v in gt_by_task.most_common():
        gt_lines.append(f"- {k}: {v}")

    gt_lines.append("")
    gt_lines.append("Examples:")
    for row in gt_failed_rows[:30]:
        gt_lines.append("-" * 80)
        gt_lines.append(f"ID: {row.get('id')}")
        gt_lines.append(f"Task: {row.get('taxonomy_id')}")
        gt_lines.append(f"Source: {row.get('source_file')}")
        gt_lines.append(short_error(row.get("gt_error", ""), 1000))

    gt_validation_path.write_text("\n".join(gt_lines) + "\n", encoding="utf-8")


def evaluate_one_file(
    input_path: Path,
    ifc_dir: Path,
    output_path: Path,
    stats_path: Path,
    errors_slim_path: Path,
    error_summary_path: Path,
    gt_validation_path: Path,
    repair_mode: str,
    timeout_seconds: int,
    max_output_chars: int,
    list_mode: str,
):
    if not input_path.exists():
        raise FileNotFoundError(f"Input JSONL not found: {input_path}")

    grouped_tasks = load_grouped_tasks(input_path)

    print(f"Input: {input_path}")
    print(f"Output: {output_path}")
    print(f"IFC dir: {ifc_dir}")
    print(f"Repair mode: {repair_mode}")
    print(f"List mode: {list_mode}")
    print(f"Grouped by IFC: {len(grouped_tasks)} physical IFC models")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    task_stats: Dict[str, Dict[str, int]] = {}
    failed_rows: List[Dict[str, Any]] = []
    gt_failed_rows: List[Dict[str, Any]] = []

    with output_path.open("w", encoding="utf-8") as out_f:
        items = list(grouped_tasks.items())

        for ifc_filename, tasks in iter_with_progress(items, desc="Processing IFC Models"):
            if not ifc_filename:
                for task in tasks:
                    tid = task.get("taxonomy_id", "Unknown")
                    out_task = dict(task)
                    out_task.update({
                        "is_valid_gt": False,
                        "is_pass": False,
                        "strict_pass": False,
                        "normalized_pass": False,
                        "compare_method": "missing_source_file",
                        "gt_output": "",
                        "gt_error": "Missing source_file",
                        "gt_error_type": "MissingSourceFile",
                        "llm_output": "",
                        "llm_error": "",
                        "llm_error_type": "",
                        "llm_success": False,
                    })
                    update_stats(task_stats, tid, False, False, False, False, False)
                    failed_rows.append(make_slim_error(out_task))
                    gt_failed_rows.append(make_slim_error(out_task))
                    out_f.write(json.dumps(out_task, ensure_ascii=False) + "\n")
                out_f.flush()
                continue

            real_ifc_path = os.path.abspath(os.path.join(str(ifc_dir), ifc_filename))

            if not os.path.exists(real_ifc_path):
                for task in tasks:
                    tid = task.get("taxonomy_id", "Unknown")
                    out_task = dict(task)
                    out_task.update({
                        "is_valid_gt": False,
                        "is_pass": False,
                        "strict_pass": False,
                        "normalized_pass": False,
                        "compare_method": "missing_ifc",
                        "gt_output": "",
                        "gt_error": f"IFC file not found: {real_ifc_path}",
                        "gt_error_type": "MissingIFC",
                        "llm_output": "",
                        "llm_error": "",
                        "llm_error_type": "",
                        "llm_success": False,
                    })
                    update_stats(task_stats, tid, False, False, False, False, False)
                    failed_rows.append(make_slim_error(out_task))
                    gt_failed_rows.append(make_slim_error(out_task))
                    out_f.write(json.dumps(out_task, ensure_ascii=False) + "\n")
                out_f.flush()
                continue

            current_idx = 0

            while current_idx < len(tasks):
                q = multiprocessing.Queue()
                p = multiprocessing.Process(
                    target=_worker_process,
                    args=(
                        real_ifc_path,
                        tasks[current_idx:],
                        q,
                        repair_mode,
                        timeout_seconds,
                        max_output_chars,
                        list_mode,
                    ),
                )

                p.start()

                processed_in_this_batch = 0
                tasks_in_batch = len(tasks) - current_idx
                max_allowed_time = (tasks_in_batch * (2 * timeout_seconds + 2)) + 60
                start_time = time.time()

                while current_idx + processed_in_this_batch < len(tasks):
                    try:
                        res = q.get(timeout=0.5)

                        task = dict(tasks[current_idx + processed_in_this_batch])
                        tid = task.get("taxonomy_id", "Unknown")

                        is_valid_gt = bool(res["gt_success"])
                        llm_success = bool(res["llm_success"])
                        is_pass = bool(res["normalized_pass"])
                        strict_pass = bool(res["strict_pass"])
                        llm_repaired = bool(res.get("llm_repaired", False))

                        update_stats(
                            task_stats=task_stats,
                            tid=tid,
                            is_valid_gt=is_valid_gt,
                            is_pass=is_pass,
                            strict_pass=strict_pass,
                            llm_success=llm_success,
                            llm_repaired=llm_repaired,
                        )

                        task.update({
                            "is_valid_gt": is_valid_gt,
                            "is_pass": is_pass,
                            "strict_pass": strict_pass,
                            "normalized_pass": is_pass,
                            "compare_method": res.get("compare_method", ""),

                            "gt_output": res["gt_out"],
                            "gt_error": res["gt_err"],
                            "gt_error_type": infer_error_type(res["gt_err"]),

                            "llm_success": llm_success,
                            "llm_output": res["llm_out"],
                            "llm_error": res["llm_err"],
                            "llm_error_type": infer_error_type(res["llm_err"]),
                            "error_trace": res["llm_err"],

                            "llm_repair_log": res.get("llm_repair_log", []),
                            "llm_repaired": llm_repaired,
                        })

                        if not is_pass:
                            slim = make_slim_error(task)
                            failed_rows.append(slim)
                            if not is_valid_gt:
                                gt_failed_rows.append(slim)

                        out_f.write(json.dumps(task, ensure_ascii=False) + "\n")
                        out_f.flush()

                        processed_in_this_batch += 1

                    except queue.Empty:
                        if not p.is_alive():
                            break

                        if time.time() - start_time > max_allowed_time:
                            print(
                                f"\n[FATAL] Worker timeout for IFC={ifc_filename}, "
                                f"remaining={tasks_in_batch}, limit={max_allowed_time}s. Terminating."
                            )
                            p.terminate()
                            p.join()
                            break

                if p.is_alive():
                    p.terminate()

                p.join()

                if processed_in_this_batch == 0:
                    poison_task = dict(tasks[current_idx])
                    tid = poison_task.get("taxonomy_id", "Unknown")

                    print(
                        f"\n[WARNING] Poison task caused process crash. "
                        f"Marking zero and isolating: id={poison_task.get('id')}, task={tid}"
                    )

                    update_stats(
                        task_stats=task_stats,
                        tid=tid,
                        is_valid_gt=True,
                        is_pass=False,
                        strict_pass=False,
                        llm_success=False,
                        llm_repaired=False,
                    )

                    poison_task.update({
                        "is_valid_gt": True,
                        "is_pass": False,
                        "strict_pass": False,
                        "normalized_pass": False,
                        "compare_method": "process_crashed",
                        "gt_output": "",
                        "gt_error": "",
                        "gt_error_type": "",
                        "llm_success": False,
                        "llm_output": "",
                        "llm_error": "Process Crashed (Segmentation fault / OS Killed)",
                        "llm_error_type": "ProcessCrashed",
                        "error_trace": "Process Crashed (Segmentation fault / OS Killed)",
                        "llm_repair_log": [],
                        "llm_repaired": False,
                    })

                    failed_rows.append(make_slim_error(poison_task))
                    out_f.write(json.dumps(poison_task, ensure_ascii=False) + "\n")
                    out_f.flush()

                    current_idx += 1

                else:
                    current_idx += processed_in_this_batch

    summary_text = build_summary(
        task_stats,
        title=f"Evaluation Results - Fast Clean Evaluator ({input_path.name})",
    )

    print(summary_text)
    stats_path.write_text(summary_text + "\n", encoding="utf-8")

    write_error_reports(
        errors_slim_path=errors_slim_path,
        error_summary_path=error_summary_path,
        gt_validation_path=gt_validation_path,
        failed_rows=failed_rows,
        gt_failed_rows=gt_failed_rows,
    )

    print(f"Saved result: {output_path}")
    print(f"Saved stats:  {stats_path}")


def infer_error_type(err: str) -> str:
    if not err:
        return ""

    first_line = err.strip().splitlines()[-1] if err.strip().splitlines() else err.strip()

    m = re.match(r"([A-Za-z_][A-Za-z0-9_]*):", first_line)
    if m:
        return m.group(1)

    if "TimeoutException" in err:
        return "TimeoutException"

    if "Process Crashed" in err:
        return "ProcessCrashed"

    if "SyntaxError" in err:
        return "SyntaxError"

    if "AttributeError" in err:
        return "AttributeError"

    if "TypeError" in err:
        return "TypeError"

    return "Error"


def make_slim_error(task: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": task.get("id"),
        "taxonomy_id": task.get("taxonomy_id"),
        "source_file": task.get("source_file"),
        "is_valid_gt": task.get("is_valid_gt"),
        "is_pass": task.get("is_pass"),
        "strict_pass": task.get("strict_pass"),
        "normalized_pass": task.get("normalized_pass"),
        "compare_method": task.get("compare_method"),

        "gt_output": task.get("gt_output", ""),
        "llm_output": task.get("llm_output", ""),

        "gt_error_type": task.get("gt_error_type", ""),
        "llm_error_type": task.get("llm_error_type", ""),

        "gt_error": short_error(task.get("gt_error", "")),
        "llm_error": short_error(task.get("llm_error", "") or task.get("error_trace", "")),

        "llm_repaired": task.get("llm_repaired", False),
        "llm_repair_log": task.get("llm_repair_log", []),
    }


# ============================================================
# Path helpers and batch six
# ============================================================

def derive_output_paths(input_path: Path) -> Tuple[Path, Path, Path, Path, Path]:
    """
    Naming convention:
    xxx_generated.jsonl -> xxx_result.jsonl

    Additional reports:
    xxx_result_stats.txt
    xxx_result_errors_slim.jsonl
    xxx_result_error_summary.txt
    xxx_result_gt_validation_report.txt
    """
    base = input_path.stem

    if "generated" in base:
        result_base = base.replace("generated", "result")
    else:
        result_base = base + "_result"

    run_dir = input_path.parent

    output_path = run_dir / f"{result_base}.jsonl"
    stats_path = run_dir / f"{result_base}_stats.txt"
    errors_slim_path = run_dir / f"{result_base}_errors_slim.jsonl"
    error_summary_path = run_dir / f"{result_base}_error_summary.txt"
    gt_validation_path = run_dir / f"{result_base}_gt_validation_report.txt"

    return output_path, stats_path, errors_slim_path, error_summary_path, gt_validation_path


def get_six_inputs(root: Path) -> List[Path]:
    return [
        root / "runs/gpt5_4/bim_coder_gpt5.4_zeroshot_generated.jsonl",
        root / "runs/qwen_7b_instruct/bim_coder_baseline_generated.jsonl",
        root / "runs/bim_coder_7b_cot_v1/bim_coder_7b_cot_generated.jsonl",
        root / "runs/bim_coder_7b_nocot_v1/bim_coder_7b_nocot_generated.jsonl",
        root / "runs/qwen_14b_instruct/bim_coder_14b_baseline_generated.jsonl",
        root / "runs/bim_coder_14b_cot_v1/bim_coder_14b_cot_generated_v2.jsonl",
    ]


# ============================================================
# CLI
# ============================================================

def parse_args():
    parser = argparse.ArgumentParser()

    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--ifc-dir", type=Path, default=Path("./ifc"))
    parser.add_argument("--bim-utils-dir", type=Path, default=Path("."))

    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--stats", type=Path, default=None)
    parser.add_argument("--errors-slim", type=Path, default=None)
    parser.add_argument("--error-summary", type=Path, default=None)
    parser.add_argument("--gt-validation", type=Path, default=None)

    parser.add_argument("--repair-mode", choices=["none", "conservative"], default="none")
    parser.add_argument("--timeout", type=int, default=10)
    parser.add_argument("--max-output-chars", type=int, default=10000)
    parser.add_argument("--list-mode", choices=["set", "ordered"], default="set")

    parser.add_argument("--batch-six", action="store_true")
    parser.add_argument("--root", type=Path, default=Path.cwd())

    parser.add_argument(
        "--start-method",
        choices=["spawn", "fork", "forkserver"],
        default="spawn",
        help="Use spawn to match your original script. On Linux, fork may be faster.",
    )

    return parser.parse_args()


def validate_runtime_paths(ifc_dir: Path, bim_utils_dir: Path):
    if not ifc_dir.exists():
        raise FileNotFoundError(f"IFC dir not found: {ifc_dir}")

    if not (bim_utils_dir / "bim_utils.py").exists():
        raise FileNotFoundError(f"bim_utils.py not found under: {bim_utils_dir}")


def run_single_from_args(args):
    input_path = args.input.resolve()
    ifc_dir = args.ifc_dir.resolve()
    bim_utils_dir = args.bim_utils_dir.resolve()

    validate_runtime_paths(ifc_dir, bim_utils_dir)

    if args.output is None:
        output_path, stats_path, errors_slim_path, error_summary_path, gt_validation_path = derive_output_paths(input_path)
    else:
        output_path = args.output
        stats_path = args.stats or output_path.with_name(output_path.stem + "_stats.txt")
        errors_slim_path = args.errors_slim or output_path.with_name(output_path.stem + "_errors_slim.jsonl")
        error_summary_path = args.error_summary or output_path.with_name(output_path.stem + "_error_summary.txt")
        gt_validation_path = args.gt_validation or output_path.with_name(output_path.stem + "_gt_validation_report.txt")

    evaluate_one_file(
        input_path=input_path,
        ifc_dir=ifc_dir,
        output_path=output_path,
        stats_path=stats_path,
        errors_slim_path=errors_slim_path,
        error_summary_path=error_summary_path,
        gt_validation_path=gt_validation_path,
        repair_mode=args.repair_mode,
        timeout_seconds=args.timeout,
        max_output_chars=args.max_output_chars,
        list_mode=args.list_mode,
    )


def run_batch_six(args):
    root = args.root.resolve()
    ifc_dir = args.ifc_dir.resolve()
    bim_utils_dir = args.bim_utils_dir.resolve()

    validate_runtime_paths(ifc_dir, bim_utils_dir)

    inputs = get_six_inputs(root)

    for input_path in inputs:
        print("\n" + "#" * 100)
        print(f"# Evaluating: {input_path}")
        print("#" * 100)

        if not input_path.exists():
            print(f"[SKIP] Missing input: {input_path}")
            continue

        output_path, stats_path, errors_slim_path, error_summary_path, gt_validation_path = derive_output_paths(input_path)

        evaluate_one_file(
            input_path=input_path,
            ifc_dir=ifc_dir,
            output_path=output_path,
            stats_path=stats_path,
            errors_slim_path=errors_slim_path,
            error_summary_path=error_summary_path,
            gt_validation_path=gt_validation_path,
            repair_mode=args.repair_mode,
            timeout_seconds=args.timeout,
            max_output_chars=args.max_output_chars,
            list_mode=args.list_mode,
        )


def main():
    args = parse_args()

    try:
        multiprocessing.set_start_method(args.start_method, force=True)
    except RuntimeError:
        pass

    if args.batch_six:
        run_batch_six(args)
        return

    if args.input is None:
        raise ValueError("Please provide --input, or use --batch-six.")

    run_single_from_args(args)


if __name__ == "__main__":
    main()