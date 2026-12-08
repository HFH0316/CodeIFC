"""Retrieve examples from the public CodeIFC train split without executing their programs.

Example selection excludes matching record IDs, normalized questions, and
(source_id, taxonomy_id, reference_program) tuples. The paper's internal run
also compared the private construction context in the info field. The public
records support only the three checks above, which can produce different neighbors.
"""
import argparse
import ast
from collections import Counter, defaultdict
from itertools import product
import json
import math
from pathlib import Path
import re
from statistics import mean, median


MODES = ("R0_static_5shot", "R1_bm25_k3_clean", "R2_bm25_k5_clean", "R3_bm25_k5_xsrc")
GUID = re.compile(r"(?<![A-Za-z0-9_$])[0-3][A-Za-z0-9_$]{21}(?![A-Za-z0-9_$])")
WORDS = re.compile(r"[^\W_]+", re.UNICODE)
K1, B = 1.5, 0.75
FIELDS = ("record_id", "source_id", "taxonomy_id", "question", "reference_program")


def tokens(question):
    return WORDS.findall(GUID.sub(" IFCGUID ", question).casefold())


def keys(row):
    return row["record_id"], row["question"].strip().lower(), (
        row["source_id"], row["taxonomy_id"], row["reference_program"]
    )


def family(row):
    return row["taxonomy_id"].removeprefix("Cell ").split(".")[0]


def read_rows(path):
    rows, seen = [], set()
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or any(not isinstance(row.get(field), str) for field in FIELDS):
                raise ValueError(f"{path.name}:{line_number}: expected a public question/program record")
            if not row["record_id"] or row["record_id"] in seen:
                raise ValueError(f"{path.name}:{line_number}: duplicate or missing record_id")
            seen.add(row["record_id"])
            rows.append(row)
    if not rows:
        raise ValueError(f"{path.name}: empty input")
    return rows


def valid_program(program):
    try:
        return bool(ast.parse(program).body)
    except (SyntaxError, ValueError):
        return False


def blocked_keys(rows):
    blocked = (set(), set(), set())
    for row in rows:
        for values, value in zip(blocked, keys(row)):
            values.add(value)
    return blocked


def overlaps(candidate_keys, blocked):
    return any(value in values for value, values in zip(candidate_keys, blocked))


def audit_selection(query, examples, mode):
    """Check target/example and example/example overlap on all three public keys."""
    expected = 3 if mode == MODES[1] else 5
    if len(examples) != expected:
        raise ValueError(f"{mode} requires {expected} eligible examples")
    for column in zip(*(keys(row) for row in [query, *examples])):
        if len(set(column)) != len(column):
            raise ValueError("Leakage detected in a public exclusion key")
    if mode == MODES[3] and any(row["source_id"] == query["source_id"] for row in examples):
        raise ValueError("Cross-source selection contains a same-source example")


class Retriever:
    def __init__(self, train):
        self.rows, self.lengths, self.keys = {}, {}, {}
        self.postings = defaultdict(list)
        for i, row in enumerate(train):
            if not valid_program(row["reference_program"]):
                continue
            words = tokens(row["question"])
            self.rows[i] = row
            self.keys[i] = keys(row)
            self.lengths[i] = len(words)
            for word, frequency in Counter(words).items():
                self.postings[word].append((i, frequency))
        if not self.rows:
            raise ValueError("Training data has no syntactically valid reference programs")
        self.average_length = mean(self.lengths.values())
        n = len(self.rows)
        self.idf = {
            word: math.log1p((n - len(entries) + 0.5) / (len(entries) + 0.5))
            for word, entries in self.postings.items()
        }

    def static_examples(self, queries):
        """Choose one example per family nearest its median question and code lengths."""
        blocked = blocked_keys(queries)
        eligible = [i for i in self.rows if not overlaps(self.keys[i], blocked)]
        choices = []
        for group in "12345":
            members = [i for i in eligible if family(self.rows[i]) == group]
            if not members:
                raise ValueError(f"Insufficient eligible data for static family {group}")
            q_med = median(self.lengths[i] for i in members)
            p_med = median(len(self.rows[i]["reference_program"]) for i in members)

            def distance(i):
                return (abs(self.lengths[i] - q_med) / max(q_med, 1) +
                        abs(len(self.rows[i]["reference_program"]) - p_med) / p_med, i)

            # Record IDs are unique and the program tuple includes the family-specific
            # cell. Only question text can collide across families. Four other families
            # can use at most four texts, so five distinct candidates per family suffice.
            options = {}
            for i in sorted(members, key=distance):
                options.setdefault(self.keys[i][1], i)
                if len(options) == 5:
                    break
            choices.append(list(options.values()))
        for combination in product(*choices):
            if len({self.keys[i][1] for i in combination}) == 5:
                return list(combination)
        raise ValueError("No five distinct static questions cover all families")

    def ranked(self, query):
        scores = defaultdict(float)
        for word, query_frequency in Counter(tokens(query["question"])).items():
            for i, tf in self.postings.get(word, ()):
                length_term = 1 - B + B * self.lengths[i] / self.average_length
                scores[i] += query_frequency * self.idf[word] * tf * (K1 + 1) / (tf + K1 * length_term)
        return sorted(self.rows, key=lambda i: (-scores.get(i, 0.0), i)), scores

    def neighbors(self, query, mode, ranking, scores):
        blocked = blocked_keys([query])
        selected = []
        for i in ranking:
            if mode == MODES[3] and self.rows[i]["source_id"] == query["source_id"]:
                continue
            if overlaps(self.keys[i], blocked):
                continue
            selected.append(i)
            for values, value in zip(blocked, self.keys[i]):
                values.add(value)
            if len(selected) == (3 if mode == MODES[1] else 5):
                break
        audit_selection(query, [self.rows[i] for i in selected], mode)
        return [{
            "record_id": self.rows[i]["record_id"],
            "train_index": i,
            "score": None if mode == MODES[0] else scores.get(i, 0.0),
            "same_source": self.rows[i]["source_id"] == query["source_id"],
        } for i in selected]


def retrieve(train, queries, modes):
    index = Retriever(train)
    static = index.static_examples(queries) if MODES[0] in modes else []
    for query in queries:
        ranked, scores = index.ranked(query) if any(mode != MODES[0] for mode in modes) else ([], {})
        for mode in modes:
            examples = index.neighbors(query, mode, static if mode == MODES[0] else ranked, scores)
            yield {"query_record_id": query["record_id"], "mode": mode, "neighbors": examples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True, type=Path)
    parser.add_argument("--queries", required=True, type=Path, help="Public benchmark or preview JSONL")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="all")
    parser.add_argument("--output", required=True, type=Path, help="New JSONL file of ranked training IDs")
    args = parser.parse_args()
    train, queries = read_rows(args.train), read_rows(args.queries)
    modes = MODES if args.mode == "all" else (args.mode,)
    # Finish all exclusion checks before saving any ranking.
    results = list(retrieve(train, queries, modes))
    with args.output.open("x", encoding="utf-8") as stream:
        for row in results:
            stream.write(json.dumps(row) + "\n")
    checked = sum(len(row["neighbors"]) for row in results)
    print(f"{len(queries)} queries, {len(modes)} modes, {checked} query/example pairs passed the public overlap audit.")


if __name__ == "__main__":
    main()
