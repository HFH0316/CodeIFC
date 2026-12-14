"""Recalculate the matching rates, token means and API costs in Table 7."""

import argparse
import csv
from pathlib import Path


# Counts from the study's shared BPE token accounting. Rates are historical
# integer nano-USD per token (ordinary input, cached system input, output).
SYSTEM_TOKENS = 1645
QUESTION_TOTAL = 42017
OUTPUT_TOTALS = {
    ("Qwen14", "IFC-SFT"): 288533,
    ("DS-V4-Pro", "External"): 256042,
    ("GPT-5.4", "External"): 273787,
    ("Claude Opus 5", "External"): 260427,
    ("GPT-5.5", "External"): 267159,
}
RATES = {
    "Qwen14": (0, 0, 0),
    "DS-V4-Pro": (1320, 44, 3960),
    "GPT-5.4": (2500, 250, 15000),
    "Claude Opus 5": (5000, 500, 25000),
    "GPT-5.5": (5000, 500, 30000),
}
# Family-conditioned policy, columns: requests, matched, question and output tokens.
SELECTED = {
    "Qwen14": (500, 410, 14722, 105528),
    "GPT-5.5": (750, 592, 27295, 169858),
}


def expenses(model, n, question, output):
    ordinary, cached, completion = RATES[model]
    variable = ordinary * question + completion * output
    system = SYSTEM_TOKENS * n
    return system * ordinary + variable, system * cached + variable


def table_row(model, n, passed, output, fees):
    return [
        model, f"{100 * passed / n:.2f}", f"{output / n:.1f}",
        *(f"{fee / (1e6 * n):.2f}" for fee in fees),
        *(f"{fee / (1e6 * passed):.2f}" for fee in fees),
    ]


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def recompute(data_dir):
    outcomes = read_csv(data_dir / "04_fig06_ten_model_outcomes_and_strict_gap.csv")
    policy = read_csv(data_dir / "07_fig10_complementarity_and_selection.csv")
    by_model = {(r["model"], r["condition"]): r for r in outcomes}
    for key, output in OUTPUT_TOTALS.items():
        row = by_model[key]
        passed = int(row["norm_match_n"])
        n = passed + int(row["crash_n"]) + int(row["completed_unmatched_n"])
        if n != 1250:
            raise ValueError(f"Unexpected benchmark denominator for {key}: {n}")
        model, condition = key
        fees = expenses(model, n, QUESTION_TOTAL, output)
        yield table_row(f"{model} {condition}", n, passed, output, fees)

    n, passed, question, output = map(sum, zip(*SELECTED.values()))
    matching = [int(r["value_1"]) for r in policy if r["block"] == "panel_c_policies"
                and r["item"] == "Five-fold family (supplied labels)"]
    if matching != [passed] or n != 1250 or question != QUESTION_TOTAL:
        raise ValueError("Family-conditioned totals disagree with the frozen comparison")
    fees = [expenses(model, count, questions, outputs)
            for model, (count, _, questions, outputs) in SELECTED.items()]
    yield table_row("Five-fold supplied family", n, passed, output, tuple(map(sum, zip(*fees))))


def main():
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data", type=Path,
                        default=Path(__file__).resolve().parent / "source_data")
    parser.add_argument("--output", type=Path, help="Write CSV here (default: stdout)")
    args = parser.parse_args()
    rows = [["condition", "pass_pct", "output_tokens_per_query", "usd_per_1k_queries",
             "cached_usd_per_1k_queries", "usd_per_1k_passes", "cached_usd_per_1k_passes"],
            *recompute(args.source_data)]
    if args.output:
        with args.output.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(rows)
    else:
        csv.writer(sys.stdout).writerows(rows)


if __name__ == "__main__":
    main()
