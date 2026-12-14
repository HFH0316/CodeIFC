# Paper source data

This index follows *CodeIFC: Executable openBIM querying with language models through source-linked IFC program supervision*. The main text contains 14 figures and 12 tables. The supplement contains Figures S1–S3 and Tables S1–S13. The nine original CSV filenames retain their production numbers. Use the display numbers below to locate results in the paper.

## Original aggregates

| Source data | Figure or table | What to check |
|---|---|---|
| [01 · capping by cell](source_data/01_fig04_25cell_capping.csv) | Figure 5 | Sum 25 cells before and after capping, then verify 50 held-out records in each cell. |
| [02 · sources by rank](source_data/02_fig04_51source_distribution_anonymized.csv) | Figure 5 | Compare train and benchmark frequencies for the 51 ranked, anonymous source IDs. |
| [03 · loss curves](source_data/03_fig05_training_loss_curves.csv) | Supplementary Figure S1 | Plot the three published loss series against step or epoch. Table 4 describes the training conditions separately. |
| [04 · ten conditions](source_data/04_fig06_ten_model_outcomes_and_strict_gap.csv) | Figure 6, Table 6, performance columns of Table 7 | Check normalized and strict match counts, runtime crashes and completed-but-unmatched outputs against the 1,250-record denominator. |
| [05 · family and operation](source_data/05_fig07_family_and_operation_rates_10models.csv) | Figure 7, Table S12 | Recalculate rates per 250 records for each family or operation. Figure 7 displays a selection of the conditions. |
| [06 · cell differences](source_data/06_fig08_25cell_sft_deltas_150cells.csv) | Figure 8 | Compare paired base/adapted counts for each of three model families, with 50 records per cell and condition. |
| [07 · complementarity and selection](source_data/07_fig10_complementarity_and_selection.csv) | Figure 10, Table 8, hybrid match rate in Table 7 | Inspect paired outcomes and compare fixed, five-fold and outcome-informed policies. |
| [08 · human and controlled access checks](source_data/08_fig11_12_human_audit_and_access_checks.csv) | Figure S2 (human review), Figure 12 (access checks) | Verify criterion totals, correspondence categories and controlled access counts. Table 5 describes the study designs. |
| [09 · access costs and reuse thresholds](source_data/09_fig13_14_graph_vs_native_costs_and_kstar.csv) | Figure 13, Figure S3, Table S13 | Compare per-source native and graph access times, preparation costs and reuse thresholds. |

Figures 1–3 explain the framework, workflow and graph representation. Figure 4 and Table 3 follow the construction-relation binding for `fzk_house_arc.ifc`, Cell 4.2, `q_827`. Figure 9 traces an individual relationship-access error. Table 1 compares prior methods. Table 2 defines the [taxonomy](../docs/TAXONOMY.md). Tables 4–5 document the model configurations and controlled-study designs. Figure 14, Table 12 and Supplementary Table S7 report six single-pass interactions with a BIM Copilot prototype. The interface trace files are outside this distribution.

## Direct JSON, retrieval and unseen-project transfer

The following 20 files comprise 19 result files and one anonymous source manifest. [Figure 11a](../assets/fig11_rag_and_unseen_transfer.png) compares full-benchmark retrieval accuracy with latency on 50 matched queries. Figure 11b pairs the two wording editions on U1–U5. The annotation for the 72 unchanged questions reports the **net change in passes**. GPT-5.5 gained two passes and lost one, for a net change of +1 (Table S11a).

| Experiment | Manuscript location | Files and their use |
|---|---|---|
| Direct JSON | Table 11, Table S8 | [Frozen preparation stages](source_data/exp1_frozen_substage_breakdown_m1_m8.csv) gives the original pipeline timings and counterfactual thresholds. [Measured direct export](source_data/exp1_direct_json_timing_m1_m8.csv) gives same-host timings and break-even thresholds by source and mode. [Equivalence checks](source_data/exp1_equivalence_check.json) summarize 48 exports across M1–M8. |
| Retrieval and latency | Figure 11a, Table 9, Table S9 | [Condition summary](source_data/exp3_summary.csv) covers the full 1,250 records and two sensitivity subsets. [Matched-50 latency](source_data/exp3_latency_matched_50.csv) contains the separate timing denominator used in Figure 11a. |
| Retrieval by category | Table S9 and supporting breakdowns | [Family](source_data/exp3_by_family.csv), [operation](source_data/exp3_by_operation.csv) and [cell](source_data/exp3_by_cell_25.csv) files report execution outcomes at three resolutions. [Retrieval diagnostics](source_data/exp3_retrieval_diagnostics.json) covers exemplar alignment and foreign identifiers. [Paired comparison with IFC-SFT](source_data/exp3_paired_vs_sft.json) counts discordant outcomes. |
| Unseen source composition | Table 10, Table S10a | [U1–U5 manifest](source_data/exp2_unseen_manifest_anonymized.csv) reports project characteristics and overlap checks. [Family allocation](source_data/exp2_source_family_counts.csv) counts records by source and family. |
| Disambiguated wording | Figure 11b, Table 10, Table S10b | [Overall](source_data/exp2_summary.csv), [family](source_data/exp2_by_family.csv), [operation](source_data/exp2_by_operation.csv) and [cell](source_data/exp2_by_cell_25.csv) aggregates describe execution on all 250 records. |
| Unedited wording and paired transitions | Figure 11b, Table 10, Tables S10b and S11a | [Paired subsets](source_data/exp2b_paired_subset_summary.csv) separate gains and losses on the 178 edited and 72 untouched questions. [Unedited summary](source_data/exp2b_unedited_summary.csv), [family](source_data/exp2b_unedited_by_family.csv) and [cell](source_data/exp2b_unedited_by_cell_25.csv) tables retain the original-wording results. |

The supplement provides additional decomposed timings (S1), reviewer agreement (S2), cell-level matches and crashes (S3–S4), composition sensitivity (S5), token accounting (S6) and prototype provenance (S7). Tables S8–S11 extend the aggregate comparisons above. Tables S12 and S13 give the family-level comparison and graph-reuse costs. The syntax-repair diagnostic in Table S11b is separate from the primary scores in Tables 6 and 10.

## Reproducing Table 7 costs

Run this command from the repository root.

```sh
python results/recompute_table7.py
```

The script prints six rows with Pass@1, output tokens per query, and estimated API costs per 1,000 queries and per 1,000 matches. Pass `--source-data DIRECTORY` for another copy of the source CSVs and `--output table7.csv` to save the result. The previous command, `python results/recompute_table8.py`, remains available for compatibility. For the model-selection results in the current Table 8, use CSV 07.

The calculation uses match counts from CSVs 04 and 07, historical API unit rates and the paper's fixed aggregate token counts. For each call, the cached scenario discounts only the 1,645-token system prompt. Questions and completions use ordinary rates. The hybrid calculation charges the 750 GPT-5.5 calls and counts tokens from all 1,250 selected outputs (275,386 tokens, or 220.3 per query). A zero API fee for local inference excludes hardware and energy costs. Live latency, deployment notes, raw completions and tokenization are outside this aggregate recalculation.
