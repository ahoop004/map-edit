#!/usr/bin/env python3
"""Generate missing track reports or refresh stale ones without touching source assets."""
import argparse
import csv
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from map_editor.services.characteristics import generate, inspect_reports, published, source_geometry
from map_editor.services.yaml_serializer import MapYamlError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Map YAML or bundle directory")
    parser.add_argument("-r", "--recursive", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Also replace outdated or invalid reports")
    mode.add_argument("--force", action="store_true", help="Replace even current reports")
    args = parser.parse_args()
    paths = [args.path]
    if args.path.is_dir():
        paths = sorted(p for p in args.path.glob("**/*.yaml" if args.recursive else "*.yaml")
                       if p.name != "collection.yaml" and not p.name.endswith("_generation.yaml"))
    if not paths:
        parser.error("No map YAML found")
    failed = 0
    for path in paths:
        try:
            if published(path):
                print("Skipped immutable dataset", path)
                continue
            source = source_geometry(path)
            status, _ = inspect_reports(source)
            if args.force or status in ("Missing", "Incomplete") or (args.refresh and status != "Current"):
                generate(source)
                print("Generated", path, f"({status})")
            else:
                print("Skipped", path, f"({status})")
        except (OSError, MapYamlError, ValueError, ArithmeticError, TypeError, KeyError, csv.Error) as exc:
            print("Failed", path, exc, file=sys.stderr)
            failed += 1
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
