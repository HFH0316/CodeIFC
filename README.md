<div align="center">

<h1>CodeIFC: Executable openBIM querying with language models through source-linked IFC program supervision</h1>
<p>Fuhao Hou<sup>1</sup> · Yinyi Wei<sup>1</sup> · Xiao Li<sup>1,∗</sup> · Zisheng Liu<sup>2</sup> · Yimo Zhu<sup>1</sup></p>
<p><sup>1</sup> CI3 Lab, Department of Civil Engineering, The University of Hong Kong, Hong Kong, China<br>
<sup>2</sup> Department of Construction Management and Intelligence, The Hong Kong Polytechnic University, Hong Kong, China<br>
<sup>∗</sup> Corresponding author</p>

[![Hugging Face Dataset](https://img.shields.io/badge/Hugging_Face-Dataset-ffce53)](https://huggingface.co/datasets/HFH0316/CodeIFC/tree/v1.0.0)
[![Code license](https://img.shields.io/badge/Code-Apache--2.0-2563a0)](LICENSE)
[![Data license](https://img.shields.io/badge/Data-CC_BY_4.0-08796d)](LICENSE-DATA)
[![Task count](https://img.shields.io/badge/Tasks-27%2C142-244c67)](docs/TAXONOMY.md)
[![Public IFCs](https://img.shields.io/badge/Public_IFCs-35_via_ifc--bench-39734c)](sources/source_manifest.json)

[Dataset](#dataset) · [Examples](#taxonomy-and-examples) · [Quickstart](#5-minute-quickstart) · [Results](#main-results-snapshot) · [Reproducibility](docs/REPRODUCIBILITY.md)

<img src="assets/fig1_framework_overview.png" width="920" alt="CodeIFC framework linking offline task construction, model generation and execution on the native IFC">

</div>

## Overview and scope

CodeIFC turns natural-language questions into Python programs that query native IFC files through IfcOpenShell. Each question and reference program share a binding to the same source model. The offline pipeline checks programs by execution and caps the number of records per taxonomy cell, retaining 27,142 of 48,897 records. At query time, users can inspect the generated code and its output.

1. **Prepare supervision offline.** On eight measured models, exporting semantic facts directly to JSON without Neo4j or bounding boxes broke even after 2–4 repeated workload sessions (Table 11).
2. **Compare fine-tuning and retrieval.** On 1,250 queries, Qwen14 reached 75.60% normalized Pass@1 after LoRA fine-tuning and 87.76% with five BM25 examples and no weight updates. The retrieval run took 2.04× as long at the median on 50 matched requests. Excluding same-source examples reduced Pass@1 on construction relations from 77.2% to 54.4% (Table 9 and Table S9).
3. **Test transfer with paired questions.** On five unseen IFC2X3 projects, BM25 led on the original wording (71.6%). GPT-5.5 led after disambiguation (96.8%). These results cover the same 250 tasks under both wording conditions (Table 10).

## Dataset

| Source access | IFCs | Training | Benchmark |
|---|---:|---:|---:|
| Pinned public files, clear upstream notices | 32 | 7,887 | 410 |
| Additional public WBDG Office files, conflicting attribution | 3 | 452 | 12 |
| Restricted models with anonymous identifiers | 16 | 17,553 | 828 |
| **Default configuration** | **51** | **25,892** | **1,250** |

The Hugging Face dataset supplies both complete JSONL splits, a schema and a byte-identical source manifest. Browse the [25-record preview](data/sample_preview.jsonl) or open the [v1.0.0 dataset](https://huggingface.co/datasets/HFH0316/CodeIFC/tree/v1.0.0). IFCs are obtained separately from [pinned upstream sources](sources/source_manifest.json). Sixteen models have no public access route. Scores on the 410- and 422-record public subsets have different denominators from the paper's 1,250-record score.

The default split holds out records from shared source models. The independent `unseen_250` configuration contains ten questions per cell from five distinct IFC2X3 projects (U1–U5), with the original and disambiguated wording paired by record. Rights restrictions limit public access to the question–program records and anonymous source statistics for these projects. The internal fine-tuning configurations, generation script, full generation prompt and individual model responses are outside this distribution. [Unseen-project records, v1.0.0](https://huggingface.co/datasets/HFH0316/CodeIFC/blob/v1.0.0/data/unseen_250.jsonl)

## Taxonomy and examples

Five information families cross five operations, from identifying a single element to enumerating a storey's contents. Expand an example to inspect its original question, program and answer. [Browse all 25 cells](docs/TAXONOMY.md).

<details>
<summary><strong>Cell 1.4</strong> · How many sites are in the model?</summary>

**Source** `fzk_house_arc.ifc` · `q_13`

```python
import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.selector
import bim_utils
from bim_utils import load_model, get_elem, get_prop, extract_color, get_related_ids

load_model("current_model.ifc")
model = bim_utils.model

elems = model.by_type("IfcSite") if model else []
print(len(elems))
```

**Stored answer** `1`

</details>

<details>
<summary><strong>Cell 3.2</strong> · Is 2lEcDW65b3OuJ8gG6PjuTE external?</summary>

**Source** `sixty5_arc.ifc` · `q_777`

```python
import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.selector
import bim_utils
from bim_utils import load_model, get_elem, get_prop, extract_color, get_related_ids

load_model("current_model.ifc")
model = bim_utils.model

elem = get_elem("2lEcDW65b3OuJ8gG6PjuTE")
val = get_prop(elem, "IsExternal")
print(str(val).upper() == "True".upper() if val is not None else False)
```

**Stored answer** `True`

</details>

<details>
<summary><strong>Cell 4.4</strong> · How many openings has 1o6iSxmUv8P91r$iXVGWW4 got?</summary>

**Source** `4351_arc.ifc` · `q_605`

```python
import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.selector
import bim_utils
from bim_utils import load_model, get_elem, get_prop, extract_color, get_related_ids

load_model("current_model.ifc")
model = bim_utils.model

subj = get_elem("1o6iSxmUv8P91r$iXVGWW4")
ids = []
for rel in (model.get_inverse(subj) if subj else []):
    if rel.is_a("IfcRelVOIDSELEMENT"):
        ids.extend(get_related_ids(rel, subj.GlobalId))
print(len(set(ids)))
```

**Stored answer** `1`

</details>

<p align="center"><img src="assets/fig2_four_stage_workflow.png" width="900" alt="Four-stage construction workflow from IFC fact binding to execution-validated records"></p>

## 5-minute quickstart

Run these commands from the root of the v1.0.0 code checkout with Python 3 and Docker available. The smoke test downloads the pinned benchmark, verifies its SHA-256 and scores the eight Duplex reference programs against themselves.

**1. Install the evaluation environment.**

```sh
docker build -t codeifc-eval -f - . <<'EOF'
FROM python:3.11-slim
COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements.txt
EOF
```

**2. Retrieve and verify the benchmark and one IFC.**

```sh
python3 - <<'PY'
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

url = "https://huggingface.co/datasets/HFH0316/CodeIFC/resolve/v1.0.0/data/benchmark.jsonl"
expected = "d23090e316aa79584d1f721d065c8b881e2f8b86b478bdaae6be25be65940b8e"
with urlopen(url, timeout=60) as response:
    benchmark = response.read()
if sha256(benchmark).hexdigest() != expected:
    raise SystemExit("Benchmark SHA-256 mismatch")
path = Path("smoke-input/benchmark.jsonl")
path.parent.mkdir(exist_ok=True)
path.write_bytes(benchmark)
PY
python3 sources/download_public_ifcs.py --sample --ifc-dir ifcs
```

**3. Run the tests and the eight-record smoke evaluation.** Reference and candidate programs execute through Python `exec`. Use an isolated container, with only the files needed for scoring mounted inside.

```sh
mkdir -p smoke-output
docker run --rm --network none --cap-drop ALL --security-opt=no-new-privileges \
  --user "$(id -u):$(id -g)" --read-only --tmpfs /tmp --pids-limit 256 --memory 4g \
  -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp \
  -v "$PWD:/code:ro" -v "$PWD/smoke-input:/data:ro" \
  -v "$PWD/smoke-output:/out" -w /code codeifc-eval sh -ec '
    python -m pytest -q -p no:cacheprovider
    python evaluation/score.py --benchmark /data/benchmark.jsonl \
      --ifc-dir ifcs --subset available --reference-baseline --output /out/run'
```

Open `smoke-output/run/summary.json` for the selected scope and denominator. Use a fresh output directory for each run. To evaluate your own submitted programs, follow [Reproducibility](docs/REPRODUCIBILITY.md). The default downloader retrieves 32 IFCs. The `--include-wbdg` option adds three files with an upstream attribution conflict. [Third-party notices](THIRD_PARTY_NOTICES.md)

Optionally export the Duplex semantic facts directly to JSON with the same image. This creates a new `duplex-facts` directory under `smoke-output` and requires no Neo4j service.

```sh
docker run --rm --network none --user "$(id -u):$(id -g)" --read-only --tmpfs /tmp -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp -v "$PWD:/code:ro" -v "$PWD/smoke-output:/out" -w /code codeifc-eval python pipeline/extract_json_no_neo4j.py --ifc ifcs/duplex_arc.ifc --mode semantic-only --output /out/duplex-facts
```

## Main results snapshot

<p align="center"><img src="assets/fig6_ten_model_results.png" width="900" alt="Full-benchmark normalized matches, strict matches and operational outcomes for ten conditions"></p>

Each row represents one fixed generation condition over all 1,250 benchmark records. Pass@1 is the normalized execution-match rate for a single candidate. Strict matching uses the evaluator's stricter comparison. [Ten-condition source data](results/source_data/04_fig06_ten_model_outcomes_and_strict_gap.csv)

| Model | Condition | Matches | Pass@1 | Strict | Crash |
|---|---|---:|---:|---:|---:|
| Qwen2.5-Coder-14B-Instruct | Base | 6 | **0.48%** | 0.32% | 98.96% |
| Qwen2.5-Coder-14B-Instruct | IFC-SFT | 945 | **75.60%** | 66.00% | 9.44% |
| Qwen2.5-Coder-7B-Instruct | Base | 26 | **2.08%** | 1.20% | 96.16% |
| Qwen2.5-Coder-7B-Instruct | IFC-SFT | 182 | **14.56%** | 14.48% | 77.52% |
| DeepSeek-Coder-7B-Instruct | Base | 162 | **12.96%** | 12.72% | 62.00% |
| DeepSeek-Coder-7B-Instruct | IFC-SFT | 258 | **20.64%** | 20.56% | 74.08% |
| GPT-5.4 | External | 822 | **65.76%** | 55.28% | 15.76% |
| GPT-5.5 | External | 919 | **73.52%** | 60.08% | 2.32% |
| DS-V4-Pro | External | 618 | **49.44%** | 40.40% | 32.72% |
| Claude Opus 5 | External | 853 | **68.24%** | 57.84% | 2.56% |

With supplied information-family labels, five-fold selection (Table 8) between adapted Qwen14 and GPT-5.5 matches **1,002/1,250 (80.16%)**. This is a selection analysis on recorded outputs. Deployment would require a way to assign families to new queries. [Selection source data](results/source_data/07_fig10_complementarity_and_selection.csv)

<p align="center"><img src="assets/fig11_rag_and_unseen_transfer.png" width="900" alt="Figure 11. Retrieval accuracy and median latency on the main benchmark, and paired wording results on five unseen IFC2X3 projects"></p>

### BM25 retrieval vs. IFC-SFT · Table 9

Pass@1 uses the original 1,250-query runs. Median request latency was measured separately on the same 50 queries for all five conditions. R3 retrieves examples exclusively from other sources. The study checked 22,500 query–example pairs for shared record keys, normalized questions and binding contexts. [Match counts](results/source_data/exp3_summary.csv) · [Matched latency](results/source_data/exp3_latency_matched_50.csv)

| Qwen14 condition | Pass@1 | Median latency |
|---|---:|---:|
| IFC-SFT, zero-shot | 75.60% | 39.16 s |
| `R0_static_5shot` | 59.28% | 53.57 s |
| `R1_bm25_k3_clean` | 87.36% | 67.66 s |
| `R2_bm25_k5_clean` | **87.76%** | 79.85 s |
| `R3_bm25_k5_xsrc` | 82.32% | 80.15 s |

### Unseen IFC2X3 transfer · Table 10

Each percentage uses the same 250 records across U1–U5. The disambiguated edition revises 178 questions and retains 72 verbatim. Across the 72 unchanged questions, each condition gained zero or one net pass between runs. Scoring used the original generated programs without syntax repair. The fixed hybrid uses IFC-SFT for families 1–2 and GPT-5.5 for families 3–5. [Paired outcomes by wording decision](results/source_data/exp2b_paired_subset_summary.csv)

| Condition | Unedited Pass@1 | Disambiguated Pass@1 |
|---|---:|---:|
| Qwen14 Base | 0.8% | 0.4% |
| Qwen14 IFC-SFT | 54.8% | 70.8% |
| GPT-5.5 | 56.0% | **96.8%** |
| Fixed hybrid | 58.8% | 88.8% |
| Qwen14 Base + BM25, k = 5 | **71.6%** | 85.2% |

## Repository structure

```text
assets/       Four paper figures
data/         One public example for each taxonomy cell
docs/         Taxonomy definitions and evaluation scopes
evaluation/   Execution evaluator, helper library and submission adapter
pipeline/     Offline task construction, validation and sampling
retrieval/    Deterministic BM25 and static exemplar selection
results/      Paper source data, figure and table index, and Table 7 cost calculations
sources/      Pinned manifest, downloader and upstream notices
tests/        Evaluator and release checks
```

## Licensing and third-party attribution

| Material | Terms |
|---|---|
| CodeIFC software | [Apache License 2.0](LICENSE) |
| Author-created task records, documentation and figures | [CC BY 4.0](LICENSE-DATA) |
| Third-party IFC models | [Per-project upstream notices](THIRD_PARTY_NOTICES.md) |
