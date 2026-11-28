"""Profile an existing local DLC consolidation using explicit column mappings."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


ROOT = Path("data/processed/dlc")
NUMERIC = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
KELVIN = re.compile(r"([1-9]\d{3})(?: *K)?", re.IGNORECASE)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames
        if not headers or len(headers) != len(set(headers)):
            raise ValueError(f"{path.name} requires unique headers")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"{path.name} contains a row with the wrong field count")
    return headers, rows


def observed_type(value):
    if re.fullmatch(r"[+-]?\d+", value):
        return "integer-like"
    if NUMERIC.fullmatch(value):
        return "decimal-like"
    if re.match(r"https?://\S+$", value):
        return "url-like"
    if re.match(r"^\d{4}-\d{2}-\d{2}(?:T.*)?$", value):
        return "date-like"
    return "text"


def column_profile(rows, column):
    types = Counter(observed_type(row[column].strip()) for row in rows if row[column].strip())
    missing = len(rows) - sum(types.values())
    return {"missing": missing, "denominator": len(rows), "missing_pct": round(100 * missing / len(rows), 4),
            "nonempty_distinct": len({row[column] for row in rows if row[column].strip()}), "observed_types": dict(types)}


def identity_profile(rows, fields):
    counts = {}
    for role in ("manufacturer", "brand", "model", "product_id", "family_code", "parent_id", "parent_marker", "relationship"):
        if column := fields.get(role):
            counts[role] = column_profile(rows, column)
    products = defaultdict(list)
    coverage = defaultdict(lambda: {"rows": 0, "models": set(), "family_codes": set()})
    for row in rows:
        if product := row[fields["product_id"]]:
            if product.strip():
                products[product].append(row)
        maker = row[fields["manufacturer"]]
        if maker.strip():
            item = coverage[maker]
            item["rows"] += 1
            for role, key in (("model", "models"), ("family_code", "family_codes")):
                if fields.get(role) and (value := row[fields[role]]).strip():
                    item[key].add(value)
    repeats = [group for group in products.values() if len(group) > 1]
    return {
        "fields": counts,
        "unique_product_ids": len(products),
        "repeated_product_ids": len(repeats),
        "rows_with_repeated_ids": sum(map(len, repeats)),
        "ids_with_differing_records": sum(len({tuple(row.values()) for row in group}) > 1 for group in repeats),
        "manufacturer_model_pairs": sum(len(item["models"]) for item in coverage.values()),
        "manufacturer_family_code_pairs": sum(len(item["family_codes"]) for item in coverage.values()),
        "by_manufacturer": {maker: {"rows": item["rows"], "distinct_models": len(item["models"]),
                                     "distinct_family_codes": len(item["family_codes"])}
                            for maker, item in sorted(coverage.items())},
    }


def batch_profile(rows, provenance, fields, batches):
    by_file = defaultdict(list)
    locators = set()
    seen = set()
    for entry in provenance:
        output_row = int(entry["output_row"])
        locator = (entry["source_file"], entry["source_sheet"], int(entry["source_row"]))
        if not 1 <= output_row <= len(rows) or locator in locators or locator[2] < 1 or not locator[0]:
            raise ValueError("invalid or repeated provenance locator")
        locators.add(locator)
        seen.add(output_row)
        by_file[entry["source_file"]].append(rows[output_row - 1])
    if len(seen) != len(rows):
        raise ValueError("provenance does not cover every consolidated row")
    if unknown := set(batches) - set(by_file):
        raise ValueError(f"export metadata names {len(unknown)} files absent from provenance")

    distribution = {}
    ids = {}
    for filename, batch in sorted(by_file.items()):
        metadata = batches.get(filename, {})
        ids[filename] = {row[fields["product_id"]] for row in batch if row[fields["product_id"]].strip()}
        cct = [row[fields["reported_cct"]].strip() for row in batch]
        parsed = [int(match[1]) for value in cct if (match := KELVIN.fullmatch(value))]
        band = metadata.get("cct_band_kelvin")
        if band is not None and (not isinstance(band, list) or len(band) != 2
                                 or any(type(bound) is not int for bound in band) or not 0 < band[0] <= band[1]):
            raise ValueError("CCT band must be two ordered positive integers")
        outside = sum(not band[0] <= value <= band[1] for value in parsed) if band is not None else None
        distribution[filename] = {"export_metadata": metadata, "source_records": len(batch),
                                  "unique_ids": len(ids[filename]), "reported_cct_parseable": len(parsed),
                                  "reported_cct_missing": cct.count(""),
                                  "reported_cct_unparsed": len(cct) - cct.count("") - len(parsed),
                                  "outside_filename_cct_band": outside,
                                  "reported_cct_counts_kelvin": dict(sorted(Counter(parsed).items()))}
    memberships = Counter(product for batch_ids in ids.values() for product in batch_ids)
    return {"files": distribution, "ids_in_multiple_files": sum(count > 1 for count in memberships.values()),
            "pairwise_id_overlap": [{"files": [a, b], "shared_ids": len(ids[a] & ids[b])}
                                    for a, b in combinations(ids, 2)]}


def profile(catalog, provenance, mapping):
    headers, rows = read_csv(catalog)
    if not rows:
        raise ValueError("catalog has no records")
    fields = mapping["fields"]
    attributes = mapping["attributes"]
    for role in ("product_id", "manufacturer", "model", "reported_cct"):
        if not fields.get(role):
            raise ValueError(f"required field mapping is absent: {role}")
    mapped = {column for column in fields.values() if column} | {
        column for choices in attributes.values() for column in choices.values()
    }
    if unknown := mapped - set(headers):
        raise ValueError(f"{len(unknown)} mapped columns are absent from the catalog")

    profiles = {header: column_profile(rows, header) for header in headers}
    _, provenance_rows = read_csv(provenance)
    identity = identity_profile(rows, fields)
    reference = mapping.get("reported_search_results")
    distributions = {role: dict(Counter(row[fields[role]] for row in rows)) if fields.get(role) else None
                     for role in ("category", "subcategory", "primary_use", "size", "parent_marker", "relationship", "reported_cct")}
    evidence = {}
    for attribute, choices in attributes.items():
        evidence[attribute] = {
            "sources": {kind: {"column": column, **profiles[column]} for kind, column in choices.items()},
            "rows_with_any_value": sum(any(row[column].strip() for column in choices.values()) for row in rows),
            "denominator": len(rows),
        }
    parse_failures = {}
    for role in mapping.get("numeric_roles", []):
        column = fields[role]
        parse = KELVIN if role == "reported_cct" else NUMERIC
        parse_failures[role] = {"column": column, "invalid_nonempty": sum(
            bool(row[column].strip()) and not bool(parse.fullmatch(row[column].strip())) for row in rows
        ), "denominator_nonempty": len(rows) - profiles[column]["missing"]}
    return {
        "rows": len(rows), "columns": len(headers), "ordered_headers": headers,
        "catalog_sha256": sha256(catalog.read_bytes()).hexdigest(), "field_mapping": fields,
        "column_profiles": profiles, "identity": identity, "parse_failures": parse_failures,
        "distributions": distributions, "export_metadata": mapping.get("export_metadata", {}),
        "by_export": batch_profile(rows, provenance_rows, fields, mapping.get("batches", {})),
        "reported_search_results": reference,
        "unique_ids_minus_reference": identity["unique_product_ids"] - reference if reference is not None else None,
        "planned_schema_evidence": evidence,
        "interpretation": [
            "Counts use exact source strings. Family codes and rows are not independently verified product families or configurations.",
            "A populated reported or tested field is evidence of field coverage, not proof of a valid setting combination.",
            "CCT comparison uses the reported single-value field and filename bands, not a reconstruction of portal filter behavior.",
            *mapping.get("observations", []),
        ],
        "recommendation": "Use for optional private checks of identified records with like-for-like evidence. Use independent manufacturer documents for the demo and defer further DLC acquisition until a specific validation gap warrants it.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=ROOT / "dlc_products.csv")
    parser.add_argument("--provenance", type=Path, default=ROOT / "dlc_products.provenance.csv")
    parser.add_argument("--mapping", type=Path, required=True, help="local JSON with fields, attributes and optional batches")
    parser.add_argument("--output", type=Path, default=ROOT / "profiling_report.json")
    args = parser.parse_args(argv)
    if args.output.resolve() in {path.resolve() for path in (args.catalog, args.provenance, args.mapping)}:
        parser.error("output must be different from every input")
    try:
        report = profile(args.catalog, args.provenance, json.loads(args.mapping.read_text(encoding="utf-8-sig")))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=args.output.parent, delete=False) as stream:
            staged = Path(stream.name)
        try:
            staged.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            staged.replace(args.output)
        finally:
            staged.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Profiling failed: {exc}\n")
    print(f"Profiled {report['rows']} rows and {report['columns']} columns locally.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
