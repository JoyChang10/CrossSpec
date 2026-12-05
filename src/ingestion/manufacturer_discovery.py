"""Compare explicit PDF anchors with local DLC discoverability signals."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from src.ingestion.dlc_profiling import read_csv


def report(directory, manifest, rules):
    mapping = json.loads((directory / "profiling_mapping.json").read_text(encoding="utf-8-sig"))["fields"]
    _, dlc = read_csv(directory / "dlc_products.csv")
    _, sources = read_csv(manifest)
    models = defaultdict(dict)
    for row in dlc:
        name = row[mapping["manufacturer"]].strip().casefold()
        model = row[mapping["model"]].strip().upper()
        if name and model:
            models[name][row[mapping["product_id"]]] = model
    current = [row for row in sources if row["status"] in {"included", "duplicate"}]
    families = defaultdict(list)
    for row in current:
        families[row["manufacturer"], row["family"]].append(row)
    coverage = []
    for (manufacturer, family), candidates in sorted(families.items()):
        rule = rules.get(manufacturer, {})
        names = rule.get("dlc_names", [manufacturer])
        strings = {pid: model for name in names for pid, model in models[name.strip().casefold()].items()}
        family_rule = rule.get("families", {}).get(family, {})
        batch_anchors = {row["model"].upper() for row in candidates}
        exact = {value.upper() for value in family_rule.get("exact_model_anchors", [])}
        if not exact <= batch_anchors:
            raise ValueError(f"a declared exact anchor is absent for {manufacturer} / {family}")
        prefixes = tuple(x.upper() for x in family_rule.get("possible_model_prefixes", []))
        hits = {pid for pid, model in strings.items() if model in exact}
        possible = {pid for pid, model in strings.items() if model.startswith(prefixes)} - hits
        coverage.append({"manufacturer": manufacturer, "family": family, "documents": len({r["sha256"] for r in candidates}),
                         "manufacturer_dlc_ids": len(strings), "exact_model_text_ids": len(hits),
                         "possible_family_prefix_ids": len(possible), "anchors": sorted(batch_anchors)})
    return {"current_distinct_pdfs": len({row["sha256"] for row in current}),
            "distinct_manufacturer_families": len(families), "manufacturer_count": len({r["manufacturer"] for r in current}),
            "distinct_document_anchors": len({(r["manufacturer"], r["model"]) for r in current}),
            "reviewed_exact_model_anchors": sum(len(family.get("exact_model_anchors", []))
                for rule in rules.values() for family in rule.get("families", {}).values()),
            "failures": [dict(url=r["url"], error=r["error"], manufacturer=r["manufacturer"], family=r["family"])
                         for r in sources if r["status"] == "rejected"],
            "manufacturer_dlc_counts": dict(Counter({name: len(rows) for name, rows in models.items()}).most_common()),
            "families": coverage,
            "interpretation": "An exact model string or family-prefix lead is a discovery signal. Configuration identity remains unconfirmed."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dlc-dir", type=Path, default=Path("data/processed/dlc"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manufacturer_manifest.csv"))
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/processed/manufacturer_discovery.summary.json"))
    args = parser.parse_args(argv)
    try:
        if args.output.suffix != ".json" or args.output.resolve() in {args.manifest.resolve(), args.rules.resolve(), (args.dlc_dir / "profiling_mapping.json").resolve()}:
            raise ValueError("provide a separate JSON output path")
        result = report(args.dlc_dir, args.manifest, json.loads(args.rules.read_text(encoding="utf-8-sig")))
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Discovery report failed: {exc}\n")
    print(f"Reviewed overlap leads for {result['current_distinct_pdfs']} distinct PDFs and {result['distinct_manufacturer_families']} families.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
