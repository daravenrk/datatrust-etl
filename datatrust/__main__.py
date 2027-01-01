"""Command-line interface."""
from argparse import ArgumentParser
import csv
import json
from pathlib import Path
import sqlite3
import sys
from .pipeline import ROOT, export_batch, run


def main() -> int:
    parser = ArgumentParser(description="DataTrust ETL: deterministic, auditable synthetic data correction")
    parser.add_argument("--input", type=Path, default=ROOT / "fixtures", help="Directory of synthetic CSV files")
    parser.add_argument("--rules", type=Path, default=ROOT / "config/rules.json")
    parser.add_argument("--db", type=Path, default=ROOT / "run/ledger.sqlite")
    parser.add_argument("--out", type=Path, default=ROOT / "run/outputs")
    parser.add_argument("--stage", type=Path, help="Optional .NET extraction manifest (parity-checked)")
    parser.add_argument("--fail-on-quarantine", action="store_true", help="Exit 2 after successful audit/export if exceptions remain")
    args = parser.parse_args()
    try:
        summary, cached = run(args.input, args.rules, args.db, args.stage)
        dest = export_batch(args.db, args.out, summary)
    except (OSError, ValueError, csv.Error, sqlite3.Error, RuntimeError) as exc:
        print(f"DataTrust ETL failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"batch":summary,"reused_existing_batch":cached,"outputs":str(dest)},indent=2))
    return 2 if args.fail_on_quarantine and summary["quarantined"] else 0


if __name__ == "__main__":
    sys.exit(main())
