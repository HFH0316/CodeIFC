# Reproducing an evaluation

## Start with the denominator

| Scope | Required files | Training records associated with these files | Benchmark records | Interpretation |
|---|---|---:|---:|---|
| `public_32` | 32 checksum-verified IFCs with clear upstream licensing | 7,887 | 410 | Re-execute submitted programs on the default public subset. |
| `public_35` | The above plus all three WBDG Office files | 8,339 | 422 | Opt-in subset after reviewing the attribution discrepancy. |
| `available` | One or more checksum-verified public IFCs | Depends on selection | Depends on selection | Smoke test or partial coverage. A duplex-only run selects eight benchmark records. |
| `full` | All 51 correct IFC bindings, including 16 restricted models | 25,892 | 1,250 | Restricted-source access is required. Public distribution supports full-record inspection. |

These four scorer scopes apply to the `default` configuration, which holds out **records** from shared source models. Its benchmark allocates 50 records to each of 25 taxonomy cells. Public IFC availability selects a different mix of tasks and sources. Report the subset, its size and any WBDG opt-in alongside the score. Public-subset rates cannot be read as full-benchmark rates. The independent `unseen_250` configuration has a different schema and five restricted execution targets.

For `full`, an authorized holder supplies the restricted files under their anonymous IDs and an independently obtained `--private-checksums private-hashes.json`. The JSON object maps each of the 16 anonymous filenames to its trusted SHA-256. This material remains with the holder.

## From questions to scores

1. Obtain the versioned dataset and code packages. Verify each package's `SHA256SUMS`. Keep the manifest beside the code and use the whole distributed benchmark file as the scorer input.
2. Fetch the required models with [the downloader](../sources/download_public_ifcs.py). The manifest pins public downloads by commit and content hash. The Molio entry uses an older pinned revision. Downloads establish identity with the release manifest. The original experiments did not record historical checksums for every execution.
3. Generate a single candidate program per selected record. Supply only `question` as the query text. Keep `record_id` as external bookkeeping. The source IFC is the backend execution target. Gold programs, answers and taxonomy labels are evaluator or analysis fields.
4. Score in the isolated environment described in [SECURITY.md](../SECURITY.md). Pass `--candidates candidates.jsonl --generation-config <configuration-name>` in place of `--reference-baseline`. Each JSON line contains `record_id` and `candidate_program`. Keep `summary.json` with the results and distinguish strict from normalized matching.

The evaluator reruns the reference against the same model and compares captured outputs. `stored_answer` retains the construction snapshot, including literal `None` strings. Construction-time answers can differ from outputs on a later software stack. For a reference-against-reference smoke test, follow the [quickstart](../README.md#5-minute-quickstart).

## Checking the paper

[The source-data index](../results/README.md) maps the nine original CSVs and twenty additional source-data files to the revised manuscript. It describes the scope of the offline calculation of Table 7 costs with [`recompute_table7.py`](../results/recompute_table7.py). Ten frozen generation conditions are represented in the original comparison. Recreating their model responses would require their exact generation configuration and private run materials. Repeating the historical adaptation would also require the original training recipes and environment.

The five-fold family-conditioned comparison in Table 8 selects between two recorded model outputs using a supplied information-family label. Its 80.16% normalized match rate describes potential under that condition. The 88.00% per-record oracle uses known outcomes. Figure 14, Table 12 and Table S7 document six selected single-pass BIM Copilot runs on one IFC4 model.

## Experiment 1 · Direct JSON preparation

The [direct extractor](../pipeline/extract_json_no_neo4j.py) reads native IFC through IfcOpenShell and emits node and edge records without a Neo4j service. Mode `with-AABB` retains the six world-coordinate bounding-box fields. Mode `semantic-only` skips the bounding-box calculation. The [pipeline guide](../pipeline/README.md) covers both modes and the graph database used by the full offline construction pipeline.

Use the Duplex command in the [quickstart](../README.md#5-minute-quickstart) to inspect the output on a pinned public model. Table 11 and Supplementary Table S8 compare same-host timings on eight models and report 48 equivalence checks. Semantic-only preparation broke even after 2–4 measured workload sessions on these models. To interpret that threshold, use the measured conversion and access times for the selected mode. The frozen-stage table also contains separate counterfactual estimates. [Measured timings](../results/source_data/exp1_direct_json_timing_m1_m8.csv) · [Equivalence checks](../results/source_data/exp1_equivalence_check.json)

## Experiment 3 · Retrieve training exemplars

The [retriever](../retrieval/bm25_retriever.py) selects demonstration records locally from the published training set. Given local copies of the two v1.0.0 dataset splits, run from the code repository root:

```sh
python retrieval/bm25_retriever.py --train ../codeifc-hf-dataset/data/train.jsonl \
  --queries ../codeifc-hf-dataset/data/benchmark.jsonl --mode all --output neighbors.jsonl
```

R0 selects five static examples. R1 and R2 use BM25 with three and five neighbors, respectively. R3 also uses five, excluding the query's source. The public audit checks selected pairs for shared record IDs, normalized questions and identical source/cell/reference-program combinations. The paper also checked private construction contexts across 22,500 query–example pairs. The public fields cannot reconstruct those contexts, so retrieved neighbors may differ. An independent model-generation run needs its own prompt, inference setup and model. The full experimental generation prompt, inference scripts and raw generations remain private. Use the [condition summary](../results/source_data/exp3_summary.csv) and [matched-50 timings](../results/source_data/exp3_latency_matched_50.csv) to check Table 9 and Figure 11a.

## Experiments 2 and 2B · Pair the two wording editions

The independent `unseen_250` configuration pairs original and disambiguated questions from five IFC2X3 projects (U1–U5) held outside the original 51-source collection. It contains ten records per cell. Join on `record_id`, and use `wording_decision` to distinguish the 178 revised prompts from the 72 retained prompts. Each pair shares one reference program and stored answer.

The published records support paired wording inspection. [Paired transition counts](../results/source_data/exp2b_paired_subset_summary.csv) support Table 10 and the wording comparison in Figure 11b. The five execution models are restricted. Public files therefore support inspection of the reported no-retraining experiment and its aggregate outcomes. Rerunning those executions requires authorized access to the five IFC models. The paper's primary scores use unmodified candidate programs. The targeted syntax diagnostic in Supplementary Table S11b is separate. On the 72 unchanged questions, subtract `normalized_pass_lost` from `normalized_pass_gained` to reproduce the net change in Figure 11b.
