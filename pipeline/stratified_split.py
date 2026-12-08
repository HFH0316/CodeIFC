# -*- coding: utf-8 -*-
"""Create the held-out test benchmark and remaining training split.

The split is taxonomy-stratified at the sample level. Each taxonomy cell
contributes a fixed number of held-out test samples; all remaining samples are
assigned to the training split.
"""

import argparse
import json
import random
from collections import defaultdict


def load_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def split_by_taxonomy(records, test_per_taxonomy=50, seed=42):
    rng = random.Random(seed)
    data_by_taxonomy = defaultdict(list)

    for item in records:
        data_by_taxonomy[item["taxonomy_id"]].append(item)

    test_data = []
    train_data = []
    stats = {}

    for tax_id in sorted(data_by_taxonomy.keys()):
        items = list(data_by_taxonomy[tax_id])
        rng.shuffle(items)

        test_split = items[:test_per_taxonomy]
        train_split = items[test_per_taxonomy:]

        test_data.extend(test_split)
        train_data.extend(train_split)
        stats[tax_id] = {
            "test": len(test_split),
            "train": len(train_split),
            "total": len(items),
        }

    return train_data, test_data, stats


def main():
    parser = argparse.ArgumentParser(
        description="Create taxonomy-stratified train/test splits for IFC2Graph-Bench."
    )
    parser.add_argument("--input", default="bim_qa_dataset.jsonl")
    parser.add_argument("--train-output", default="train_set_remaining_evolved_v2.jsonl")
    parser.add_argument("--test-output", default="benchmark_1250_evolved_v2.jsonl")
    parser.add_argument("--test-per-taxonomy", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    records = load_jsonl(args.input)
    train_data, test_data, stats = split_by_taxonomy(
        records,
        test_per_taxonomy=args.test_per_taxonomy,
        seed=args.seed,
    )

    for tax_id, row in stats.items():
        print(
            f"Taxonomy {tax_id}: test={row['test']}, "
            f"train={row['train']}, total={row['total']}"
        )

    write_jsonl(args.test_output, test_data)
    write_jsonl(args.train_output, train_data)

    print("-" * 40)
    print(f"Test benchmark: {args.test_output} ({len(test_data)} records)")
    print(f"Training split: {args.train_output} ({len(train_data)} records)")


if __name__ == "__main__":
    main()
