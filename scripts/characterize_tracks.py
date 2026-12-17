#!/usr/bin/env python3
"""Generate track reports. Use --align to synchronize the source geometry in place."""
import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from map_editor.services.alignment import align_bundle
from map_editor.services.runtime_inventory import inventory
from map_editor.services.characteristics import generate, inspect_reports, published, source_geometry
from map_editor.services.yaml_serializer import MapYamlError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Map YAML or bundle directory")
    parser.add_argument("-r", "--recursive", action="store_true")
    parser.add_argument("--align", action="store_true", help="Align CSV and YAML to the finish before measuring")
    parser.add_argument("--difficulty", action="store_true", help="Write difficulty JSON, CSV and annotated PNG (requires dev dependencies)")
    parser.add_argument("--advanced", action="store_true", help="Include difficulty and advanced closed-track annotations")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Also replace outdated or invalid reports")
    mode.add_argument("--force", action="store_true", help="Replace even current reports")
    args = parser.parse_args()
    args.difficulty = args.difficulty or args.advanced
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
            if args.align:
                align_bundle(path)
            source = source_geometry(path)
            status, data = inspect_reports(source)
            if args.force or args.align or status in ("Missing", "Incomplete") or (args.refresh and status != "Current"):
                data = generate(source)
                print("Generated", path, f"({status})")
            elif not args.difficulty:
                print("Skipped", path, f"({status})")
            if args.difficulty:
                from map_editor.services.difficulty import generate as annotate
                if data is None:
                    raise ValueError("Run with --refresh to update geometry reports")
                result = annotate(source, data, advanced=args.advanced)
                print("Difficulty", path, round(result["difficulty"]["overall"], 1))
        except (OSError, MapYamlError, ValueError, ArithmeticError, TypeError, KeyError, csv.Error) as exc:
            print("Failed", path, exc, file=sys.stderr)
            failed += 1
    manifest = args.path / "manifest.json"
    if not failed and args.recursive and manifest.is_file() and not published(args.path):
        try:
            if json.loads(manifest.read_text()).get("distribution") == "marl_race_runtime":
                inventory(args.path, update=True)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print("Failed", manifest, exc, file=sys.stderr)
            return 1
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
