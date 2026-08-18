"""Command-line entry points for discovery and pairing."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from microclimate_ai.config import SplitConfig, load_source_config
from microclimate_ai.data.catalog import load_assets, save_assets, save_groups, save_json
from microclimate_ai.data.discovery import discover_assets
from microclimate_ai.data.matching import build_file_groups
from microclimate_ai.data.selection import select_group_versions
from microclimate_ai.data.splitting import build_dataset_split


def _scan(config_path: Path) -> tuple[Path, list]:
    """Run discovery and persist the resulting source catalog."""

    config = load_source_config(config_path)
    assets = discover_assets(config)
    catalog_path = config.output_dir / "source_catalog.json"
    save_assets(catalog_path, assets)
    counts = Counter(asset.data_type for asset in assets)
    print(f"source_catalog={catalog_path}")
    print(f"asset_count={len(assets)}")
    for data_type, count in sorted(counts.items()):
        print(f"{data_type}={count}")
    return catalog_path, assets


def _match(
    catalog_path: Path,
    output_dir: Path,
    split_config: SplitConfig | None = None,
) -> None:
    """Build and persist Model A and Model B file groups."""

    assets = load_assets(catalog_path)
    split_policy = split_config or SplitConfig()
    grouped = build_file_groups(assets)
    for model_type, groups in grouped.items():
        matched_candidates = [group for group in groups if group.status == "matched"]
        unresolved_groups = [group for group in groups if group.status != "matched"]
        matched_groups, superseded_groups = select_group_versions(
            matched_candidates, assets
        )
        path = output_dir / f"{model_type}_file_groups.json"
        unresolved_path = output_dir / f"{model_type}_unresolved.json"
        superseded_path = output_dir / f"{model_type}_superseded.json"
        save_groups(path, matched_groups)
        save_groups(unresolved_path, unresolved_groups)
        save_groups(superseded_path, superseded_groups)
        split_manifest = build_dataset_split(
            matched_groups, model_type, split_policy
        )
        split_path = output_dir / f"{model_type}_dataset_split.json"
        save_json(split_path, split_manifest)
        print(
            f"{model_type}_groups={len(matched_groups)} "
            f"superseded={len(superseded_groups)} "
            f"unresolved={len(unresolved_groups)} "
            f"split_units={split_manifest['independent_unit_count']} "
            f"split_status={split_manifest['status']} output={path}"
        )


def build_parser() -> argparse.ArgumentParser:
    """Construct the command-line parser."""

    parser = argparse.ArgumentParser(prog="microclimate-ai")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser("scan", help="Build source_catalog.json")
    scan_parser.add_argument("--config", type=Path, required=True)

    match_parser = subparsers.add_parser("match", help="Build model file groups")
    match_parser.add_argument("--catalog", type=Path, required=True)
    match_parser.add_argument("--output-dir", type=Path, required=True)

    build_parser_instance = subparsers.add_parser("build", help="Scan and match")
    build_parser_instance.add_argument("--config", type=Path, required=True)
    return parser


def main() -> None:
    """Execute the requested discovery or matching command."""

    args = build_parser().parse_args()
    if args.command == "scan":
        _scan(args.config)
    elif args.command == "match":
        _match(args.catalog.resolve(), args.output_dir.resolve())
    else:
        config = load_source_config(args.config)
        catalog_path, _ = _scan(args.config)
        _match(catalog_path, config.output_dir, config.split)


if __name__ == "__main__":
    main()
