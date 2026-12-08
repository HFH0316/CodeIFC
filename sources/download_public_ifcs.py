"""Download and verify the pinned public IFC inputs for CodeIFC."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from urllib.request import urlopen


MANIFEST = Path(__file__).resolve().with_name("source_manifest.json")
CLEAR = "public_ifc_bench_clear"
CONFLICT = "public_ifc_bench_license_conflict"
PRIVATE = "private_restricted"


def sha256_file(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def read_manifest():
    with MANIFEST.open(encoding="utf-8") as stream:
        return json.load(stream)


def safe_name(name):
    if not isinstance(name, str) or Path(name).name != name or "\\" in name or not name.endswith(".ifc"):
        raise ValueError(f"Invalid IFC basename: {name!r}")
    return name


def select_models(rows, mode):
    if mode == "sample":
        return [row for row in rows if row["source_id"] == "duplex_arc.ifc" and row["source_availability"] == CLEAR]
    statuses = {CLEAR, CONFLICT} if mode == "include_wbdg" else {CLEAR}
    return [row for row in rows if row["source_availability"] in statuses]


def download_model(row, directory):
    target = directory / safe_name(row["source_id"])
    expected = row["sha256"]
    if target.is_file() and sha256_file(target) == expected:
        print(f"Verified existing {target.name}")
        return
    directory.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as output:
            temp_path = Path(output.name)
            with urlopen(row["download_url"], timeout=90) as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    output.write(block)
        if temp_path.stat().st_size != row["size_bytes"] or sha256_file(temp_path) != expected:
            raise ValueError(f"Size or SHA-256 mismatch for {target.name}")
        temp_path.replace(target)
        print(f"Downloaded and verified {target.name}")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--sample", dest="mode", action="store_const", const="sample", help="Duplex architectural model only")
    group.add_argument("--default", dest="mode", action="store_const", const="default", help="32 clear-license models (default)")
    group.add_argument("--include-wbdg", dest="mode", action="store_const", const="include_wbdg", help="35 models including the WBDG Office files")
    parser.add_argument("--ifc-dir", type=Path, default=Path("ifcs"))
    args = parser.parse_args()
    rows = read_manifest()
    selected = select_models(rows, args.mode or "default")
    if args.mode == "include_wbdg":
        print("WBDG Office attribution conflict: the model card names WBDG Office, while "
              "license.txt names Medical-Dental Test Files. Review the upstream notices.", flush=True)
    for row in selected:
        download_model(row, args.ifc_dir)
    train = sum(row["train_records"] for row in selected)
    benchmark = sum(row["benchmark_records"] for row in selected)
    private = sum(row["source_availability"] == PRIVATE for row in rows)
    print(f"Verified {len(selected)} IFCs covering {train:,} training and {benchmark:,}/1,250 benchmark records. "
          f"Skipped {private} private sources.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
