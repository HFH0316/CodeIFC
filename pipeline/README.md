# Constructing executable IFC tasks

Use this directory to construct new examples from IFC models you can access. See the [dataset overview](../README.md#dataset) for the released splits and the [evaluation instructions](../README.md#5-minute-quickstart) for scoring existing programs.

## Direct JSON export with IfcOpenShell

The direct exporter reads a model and writes `nodes.json`, `edges.json` and a short `measurement.json` into a new output directory. It uses the release converter's entity and relationship functions without starting Neo4j. Install IfcOpenShell and run from the repository root.

```sh
python -m pip install ifcopenshell==0.8.4.post1
python pipeline/extract_json_no_neo4j.py --ifc ifcs/duplex_arc.ifc --mode semantic-only --output duplex-facts
```

Use `--mode with-AABB` for the complete graph projection. In the eight-source study, the mode preserved node identities and properties, directed edges and selected contexts. The `semantic-only` mode omits the six minimum and maximum axis-aligned bounding-box coordinates. The remaining properties and tested request bindings matched, and measured reuse break-even ranged from two to four sessions across the eight sources (Table 11 and Supplementary Table S8).

## Start a database-backed construction run

Install the requirements, including the Neo4j and API clients, from the repository root:

```sh
python -m pip install -r requirements.txt
```

Use a dedicated, disposable Neo4j database. **The graph importer clears the connected database before processing each IFC.** Set `NEO4J_URI`, `NEO4J_USER` and `NEO4J_PASS` for that instance. Set `DEEPSEEK_API_KEY` in the environment for the question-generation and rewriting steps. The API receives model-derived context or task text. Select inputs suitable for transmission to the configured provider. `DEEPSEEK_BASE_URL` and `DEEPSEEK_MODEL` can select a compatible endpoint and model.

Set `CODEIFC_WORK_DIR` to a fresh working directory and place your source models in its `ifc/` subdirectory. Run `python pipeline/auto_pipeline.py` from the repository root. Each source gets separate intermediate files beneath the working directory. For execution validation, use a disposable container as described in [SECURITY.md](../SECURITY.md).

| Stage | Script | Input and output |
| --- | --- | --- |
| 1. Build the graph | `ifc2graph.py` | Read IFC entities, properties, quantities, geometry and relationships into Neo4j. The batch wrapper then exports nodes and relationship paths for the current source. |
| 2. Discover tasks | `graph2prompt_taxonomy.py` | Bind IFC graph records to templates for the 25 taxonomy cells. |
| 3. Write questions | `questions_taxonomy.py` | Send bound contexts to the configured model and save the resulting questions with construction metadata. |
| 4. Instantiate programs | `question_code_taxonomy.py` | Fill cell-specific Python templates from the bound parameters. |
| 5. Execute and filter | `validate_dataset.py` | Execute the programs on the corresponding IFC and retain successful, nonempty outputs. |
| 6. Rewrite wording | `style_transfer.py` | Read validated records from `question_code_raw/` and write rewritten records to `style_transfer/`. |
| 7. Cap and split | `smart_downsample.py`, `stratified_split.py` | Sample round-robin across sources within each cell, then split by taxonomy using seed 42. |

From the repository root, run stages 6 and 7 against the construction directory:

```sh
scripts_dir="$PWD/pipeline"
cd "$CODEIFC_WORK_DIR"
python "$scripts_dir/style_transfer.py"
python "$scripts_dir/smart_downsample.py" --input-dir style_transfer --output-dir capped
python "$scripts_dir/stratified_split.py" --input capped/bim_qa_dataset.jsonl \
  --train-output train.jsonl --test-output benchmark.jsonl
```

`extract_graph_data.py` provides a standalone Neo4j export. The batch wrapper writes the path representation used for task discovery. `run_part2_pipeline.py` resumes from saved questions and source models. Run it from your construction directory.

Construction produces intermediate records in the scripts' native schema. The released nine-field records preserve a specific historical split and question version. API generation, randomized sampling, source availability and later wording revisions affect the records obtained from a new run.
