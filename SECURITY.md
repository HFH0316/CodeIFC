# Executing submitted programs

**Run the scorer in an isolated, disposable container.** It executes reference and candidate Python programs with `exec` and loads native IFC libraries. Candidate code can read accessible files and invoke the operating system with the worker's privileges. Worker timeouts and exit-call handling provide process control only.

Download and hash-check IFCs before starting the scoring container. Mount code, IFCs, candidates and the benchmark read-only. Give the process a separate empty output directory, disable networking, omit credentials, and limit CPU, memory and process counts. Keep private project files outside the container. The [quickstart](README.md#5-minute-quickstart) uses a read-only root filesystem and a writable results mount.

When reporting a problem, identify the release checksums, Python/IfcOpenShell versions, subset and a minimal non-sensitive reproducer. Keep third-party IFCs, private source identifiers and credentials out of public issue attachments.
