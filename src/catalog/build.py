"""Build the local DLC-first catalog from existing, reviewed input contracts."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import duckdb
import pandas as pd

from src.catalog.schema import Configuration, DDL, Evidence, Option, Product, Source
from src.ingestion.dlc_profiling import read_csv


DLC = Path("data/processed/dlc")
PILOT = Path("data/validation/extraction_pilot")
QPL_URL = "https://designlights.org/qpl/"
ALIASES = {
    "cooper lighting solutions (formerly eaton)": "cooper lighting solutions",
    "earthtronics inc.": "earthtronics",
    "technical consumer products": "tcp lighting",
    "h e williams inc": "h.e. williams, inc.",
}
UNITS = {"watts": "W", "lumens": "lm", "cct_k": "K", "cri": "Ra", "voltage_v": "V",
         "nominal_size_ft": "ft", "actual_dimensions_in": "in"}
NUMERIC = {"watts", "lumens", "cct_k", "cri", "voltage_v"}
ATTRIBUTES = {"wattage_w": "watts", "voltage": "voltage_v", "nominal_dimensions": "nominal_size_ft",
              "actual_dimensions": "actual_dimensions_in"}
SETTING_KINDS = {"fixed_sku": "fixed_sku", "explicit_setting": "documented_setting", "explicit_pair": "partial_pair",
                 "reported_observation": "reported_observation"}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def key(prefix, *parts):
    return prefix + ":" + sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()


def present(text):
    return text if text and text.strip() else None


def identity(product):
    maker = (product.manufacturer or "").strip().casefold()
    return ALIASES.get(maker, maker), (product.model or "").strip().upper()


def normalize(attribute, text):
    text = text.strip()
    if attribute == "nominal_size_ft":
        match = re.match(r"^([1-9]\d*)\s*['’′]?\s*[x×]\s*([1-9]\d*)(?=$|[\s'’′])", text, re.I)
        return ("x".join(match.groups()) if match else None), {}
    if attribute not in NUMERIC:
        return text or None, {}
    number = r"-?(?:\d+(?:\.\d+)?|\.\d+)"
    match = re.fullmatch(rf"([<>]=?)?\s*({number})(?:\s*[-–]\s*({number}))?", text.replace(",", ""))
    if not match:
        return None, {}
    comparator, first, second = match.groups()
    a, b = Decimal(first), Decimal(second or first)
    if a > b or (attribute != "cri" and a <= 0) or (attribute == "cri" and not -100 <= a <= b <= 100):
        return None, {}
    if comparator and second:
        return None, {}
    first, second = (format(amount.normalize(), "f") for amount in (a, b))
    if comparator and comparator.startswith(">"):
        return comparator + first, {"lower_bound": float(a), "lower_inclusive": comparator == ">="}
    if comparator:
        return comparator + first, {"upper_bound": float(b), "upper_inclusive": comparator == "<="}
    return (first if a == b else f"{first}-{second}"), {
        "lower_bound": float(a), "upper_bound": float(b), "lower_inclusive": True, "upper_inclusive": True,
    }


def classify(category, nominal, mounting):
    category, mounting = (value.strip().casefold() if value else "" for value in (category, mounting))
    excluded_category = re.search(r"\b(panel|retrofit kit|downlight|high bay|strip luminaire)s?\b", category)
    excluded_mount = mounting in {"surface", "surface-only", "surface mount", "surface mount only", "non-recessed",
                                  "suspended", "suspended-only", "pendant", "pendant mount"}
    if (nominal and nominal != "2x4") or excluded_category or excluded_mount:
        return "out_of_scope"
    if nominal == "2x4" and "troffer" in category and ("recessed" in mounting or mounting in {"grid", "flange"}):
        return "in_scope"
    return "uncertain"


def evidence(product, source, attribute, raw, value, qualifier, locator, kind, status, config=None):
    normalized, bounds = normalize(attribute, value) if value is not None else (None, {})
    if normalized is not None and bounds.get("lower_bound") == bounds.get("upper_bound"):
        if qualifier.endswith(("_min", "_minimum")):
            bounds = {name: value for name, value in bounds.items() if name.startswith("lower_")}
        elif qualifier.endswith(("_max", "_maximum")):
            bounds = {name: value for name, value in bounds.items() if name.startswith("upper_")}
    return Evidence(evidence_id=key("e", product, config, source, attribute, locator, qualifier),
                    product_id=product, configuration_id=config, source_id=source, attribute=attribute,
                    raw=raw, normalized=normalized, unit=UNITS.get(attribute), qualifier=qualifier, locator=locator,
                    evidence_type=kind, validation_status=status, **bounds)


def dlc_records(directory, records):
    mapping = load_json(directory / "profiling_mapping.json")
    fields, attributes = mapping["fields"], mapping["attributes"]
    headers, rows = read_csv(directory / "dlc_products.csv")
    used = {column for column in fields.values() if column} | {column for spec in attributes.values() for column in spec.values()}
    if not used <= set(headers):
        raise ValueError("the confirmed DLC mapping does not match the catalog")
    _, manifest = read_csv(directory / "dlc_products.manifest.csv")
    _, provenance = read_csv(directory / "dlc_products.provenance.csv")
    sources = {}
    manifest_counts = {}
    for row in manifest:
        if row["status"] != "processed" or row["filename"] in sources:
            raise ValueError("invalid or duplicate DLC manifest entry")
        filename = row["filename"]
        metadata = mapping.get("batches", {}).get(filename, {})
        source = Source(source_id=key("dlc-source", filename, row["sha256"]), source_type="dlc", filename=filename,
                        sha256=row["sha256"], url=QPL_URL,
                        source_date=metadata.get("workbook_created_at") or mapping.get("export_metadata", {}).get("export_date"))
        sources[filename] = source.source_id
        manifest_counts[filename] = int(row["records"])
        records["sources"].append(source)
    origins = defaultdict(list)
    if Counter(row["source_file"] for row in provenance) != manifest_counts:
        raise ValueError("DLC manifest counts disagree with provenance")
    for row in provenance:
        origins[int(row["output_row"])].append((sources[row["source_file"]], row["source_sheet"], int(row["source_row"])))
    if set(origins) != set(range(1, len(rows) + 1)):
        raise ValueError("DLC provenance does not cover every consolidated row")

    for index, row in enumerate(rows, 1):
        def get(role):
            column = fields.get(role)
            return present(row[column]) if column else None

        raw_id = get("product_id")
        if raw_id is None:
            raise ValueError(f"DLC source ID missing on consolidated row {index}")
        product_id = key("dlc", raw_id)
        category = get("subcategory") or get("category")
        nominal, _ = normalize("nominal_size_ft", get("size") or "")
        records["products"].append(Product(product_id=product_id, source_type="dlc", manufacturer=get("manufacturer"),
            brand=get("brand"), model=get("model"), family=get("family_code"), category=category, description=get("description"),
            scope=classify(category, nominal, get("mounting"))))
        records["dlc_listings"].append(dict(dlc_id=raw_id, product_id=product_id, consolidated_row=index, raw_record=json.dumps(row, ensure_ascii=False)))
        for source, sheet, source_row in sorted(origins[index]):
            records["listing_origins"].append(dict(dlc_id=raw_id, source_id=source, sheet=sheet, source_row=source_row))
        source, sheet, source_row = min(origins[index])
        for role, columns in attributes.items():
            attribute = ATTRIBUTES.get(role, role)
            for qualifier, column in columns.items():
                raw = present(row[column])
                if raw is None:
                    continue
                option = role == "selectable_indicators" or qualifier.startswith(("reported_setting_", "reported_option_", "reported_tunable_"))
                kind = "option" if option else "tested" if qualifier == "tested" else "reported"
                name = attribute if role != "selectable_indicators" else qualifier
                if role == "voltage":
                    qualifier = {"reported_1": "reported_minimum", "reported_2": "reported_maximum"}.get(qualifier, qualifier)
                # A dimming capability/range is not a protocol. Likewise, the size is a category proxy.
                if role == "dimming":
                    name = "dimming_capability" if qualifier == "dimming_field" else "warm_dimming"
                if qualifier == "primary_use_size_proxy":
                    name = "nominal_size_ft"
                item = evidence(product_id, source, name, raw, raw, qualifier,
                                f"{sheet or 'CSV'} row {source_row}; column {column}", kind, "source_observation")
                records["evidence"].append(item)
                if option:
                    records["product_options"].append(Option(evidence_id=item.evidence_id, product_id=product_id,
                        applicability="product-level; compatible configurations not established"))
    return len(rows)


def manufacturer_records(manifest, pilot, gold, records):
    _, rows = read_csv(manifest)
    _, references = read_csv(gold)
    reviewed = {(row["document_id"], row["configuration_id"]): row for row in references}
    candidates = load_json(pilot / "candidate_configurations.json")
    anchors = {(row["document_id"], row["attributes"]["model"]["value"]) for row in candidates}
    # Only documents captured by the existing pilot contribute products in Task 1.6.
    captured = {item["document_id"] for item in load_json(pilot / "page_evidence.json")}
    accepted, per_product, config_keys = {}, {}, {}
    for row in rows:
        accepted_id = row["document_id"] if row["status"] in {"included", "duplicate", "superseded"} else None
        records["manufacturer_manifest"].append(dict(status=row["status"], source_id=accepted_id, raw_record=json.dumps(row)))
        if accepted_id and accepted_id not in accepted:
            accepted[accepted_id] = row
            records["sources"].append(Source(source_id=accepted_id, source_type="manufacturer", filename=row["filename"],
                sha256=row["sha256"], url=row["url"], source_date=present(row["retrieved_at"]), revision=present(row["revision"])))
        if accepted_id not in captured or row["status"] == "superseded":
            continue
        if (accepted_id, row["model"]) not in anchors and (row["status"] == "duplicate" or any(doc == accepted_id for doc, _ in anchors)):
            continue
        product_id = key("manufacturer", row["manufacturer"], row["model"])
        per_product.setdefault(product_id, Product(product_id=product_id, source_type="manufacturer", manufacturer=row["manufacturer"],
            family=row["family"], model=row["model"], category="troffer", scope="in_scope"))
    if not captured <= set(accepted):
        raise ValueError("a pilot PDF is absent from the manufacturer manifest")

    for row in candidates:
        doc, config = row["document_id"], row["configuration_id"]
        attributes = row["attributes"]
        maker, model = (attributes[name]["value"] for name in ("manufacturer", "model"))
        product_id = key("manufacturer", maker, model)
        if product_id not in per_product or (doc, config) not in reviewed:
            raise ValueError("candidate lacks a source product or reference row")
        reference = reviewed[doc, config]
        if not any(item["document_id"] == doc and item["model"] == model and item["url"] == row["source_url"] for item in rows):
            raise ValueError("candidate source URL and model do not match the manifest")
        # Owner review alone does not promote extraction to verified in the pilot build.
        config_id = key("setting", doc, config)
        config_keys[doc, config] = config_id
        kind = SETTING_KINDS[row["kind"]]
        size = (attributes.get("nominal_size_ft") or {}).get("value")
        mount = (attributes.get("mounting") or {}).get("value")
        records["configurations"].append(Configuration(configuration_id=config_id, product_id=product_id, kind=kind,
            validation_status="provisional", scope=classify("troffer", size, mount), order_code=model if kind == "fixed_sku" else None))
        for field, item in attributes.items():
            if not item:
                continue
            if not (1 <= item["page"] <= int(accepted[doc]["pages"]) and item["locator"].strip() and item["raw"].strip()):
                raise ValueError("invalid manufacturer observation locator or raw value")
            observation = evidence(product_id, doc, field, item["raw"], item["value"],
                f"{item['qualifier']} | reference_review={reference['review_status']}",
                f"page {item['page']}; {item['locator']}", "documented", "provisional", config_id)
            if field in NUMERIC and observation.normalized is None:
                raise ValueError(f"invalid normalized manufacturer quantity for {field}")
            records["evidence"].append(observation)
    records["products"].extend(per_product.values())
    for item in load_json(pilot / "extraction_issues.json"):
        records["extraction_issues"].append(dict(source_id=item["document_id"], detail=json.dumps(item, ensure_ascii=False)))
    return config_keys


def link_records(records, confirmation, config_keys):
    models = defaultdict(list)
    for product in records["products"]:
        maker, model = identity(product)
        if product.source_type == "manufacturer" and maker and model:
            models[maker, model].append(product.product_id)
    raw_dlc_ids = {item["product_id"]: item["dlc_id"] for item in records["dlc_listings"]}
    configs = {item.configuration_id: item.product_id for item in records["configurations"]}
    confirmed = {}
    for item in confirmation:
        basis = item["basis"].strip()
        index = (item["dlc_id"], config_keys[item["document_id"], item["pilot_configuration_id"]])
        if not basis or index in confirmed:
            raise ValueError("link confirmation needs unique configuration-level evidence")
        confirmed[index] = basis
    by_attribute = defaultdict(list)
    for item in records["evidence"]:
        if item.normalized is not None and (item.evidence_type == "documented" or
                                             (item.evidence_type == "reported" and item.qualifier == "reported")):
            by_attribute[item.product_id].append(item)
    matched = set()
    by_dlc = defaultdict(list)
    for (dlc_id, config_id), basis in confirmed.items():
        by_dlc[dlc_id].append((config_id, basis))
    for product in records["products"]:
        if product.source_type != "dlc":
            continue
        raw_id = raw_dlc_ids[product.product_id]
        maker, model = identity(product)
        alternatives = {candidate: True for candidate in models.get((maker, model), [])}
        # A listing may append explicit bracketed option clauses to the full model token.
        decorated = re.fullmatch(r"([^\[]+?)(?:\s*\[[^\[\]]+\])+", model)
        if decorated:
            for candidate in models.get((maker, decorated[1].rstrip()), []):
                alternatives.setdefault(candidate, False)
        for candidate, exact in alternatives.items():
            matches = [(config, basis) for config, basis in by_dlc[raw_id] if exact and configs[config] == candidate]
            if len(matches) > 1:
                raise ValueError("one listing has competing configuration link confirmations")
            lead = "manufacturer alias and exact model" if exact else "manufacturer alias and model token with bracketed listing options"
            config_id, basis = matches[0] if matches else (None, f"{lead}; configuration identity unresolved")
            if config_id:
                matched.add((raw_id, config_id))
            ids = dict(dlc_product_id=product.product_id, manufacturer_product_id=candidate)
            records["source_links"].append(dict(**ids, configuration_id=config_id, basis=basis, status="confirmed" if config_id else "uncertain"))
            for left in by_attribute[product.product_id]:
                for right in by_attribute[candidate]:
                    if left.attribute != right.attribute or (config_id and right.configuration_id != config_id):
                        continue
                    if incompatible(left, right):
                        records["source_conflicts"].append(dict(**ids, attribute=left.attribute, dlc_evidence_id=left.evidence_id,
                            manufacturer_evidence_id=right.evidence_id, status="review_required" if config_id else "possible_setting_difference"))
    if matched != set(confirmed):
        raise ValueError("a confirmed link has no alias-and-exact-model candidate")


def incompatible(left, right):
    if left.attribute not in NUMERIC:
        return left.normalized != right.normalized
    for a, b in ((left, right), (right, left)):
        if a.upper_bound is not None and b.lower_bound is not None:
            if a.upper_bound < b.lower_bound or (a.upper_bound == b.lower_bound and not (a.upper_inclusive and b.lower_inclusive)):
                return True
    return False


def database_report(db, expected):
    count = db.execute("SELECT count(*) FROM dlc_listings").fetchone()[0]
    if count != expected:
        raise ValueError(f"expected {expected} DLC IDs, loaded {count}")
    invalid = db.execute("""SELECT count(*) FROM evidence e JOIN configurations c USING(configuration_id)
        WHERE e.product_id <> c.product_id OR e.validation_status <> c.validation_status""").fetchone()[0]
    if invalid:
        raise ValueError("configuration evidence has incompatible identity or review status")
    if db.execute("SELECT count(*) FROM configurations WHERE validation_status = 'verified'").fetchone()[0]:
        raise ValueError("pilot build cannot promote configurations to verified")
    if db.execute("SELECT count(*) FROM product_options o JOIN evidence e USING(evidence_id) WHERE e.configuration_id IS NOT NULL OR e.product_id <> o.product_id").fetchone()[0]:
        raise ValueError("product options became configuration evidence")
    def query(sql):
        cursor = db.execute(sql)
        return [dict(zip((item[0] for item in cursor.description), row, strict=True)) for row in cursor.fetchall()]

    return {"dlc_source_ids": count, "counts": {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("sources", "products", "configurations", "evidence", "product_options", "listing_origins", "extraction_issues")},
        "scope": query("SELECT source_type, scope, count(*) AS products FROM products GROUP BY ALL ORDER BY ALL"),
        "configurations": query("SELECT kind, validation_status, scope, count(*) AS rows FROM configurations GROUP BY ALL ORDER BY ALL"),
        "links": query("SELECT status, count(*) AS pairs FROM source_links GROUP BY ALL ORDER BY ALL"),
        "unlinked": query("""SELECT source_type, count(*) AS products FROM products p WHERE NOT EXISTS
             (SELECT 1 FROM source_links l WHERE l.status = 'confirmed' AND p.product_id IN (l.dlc_product_id,l.manufacturer_product_id))
             GROUP BY ALL ORDER BY ALL"""),
        "conflicts": query("SELECT status, attribute, count(*) AS observations FROM source_conflicts GROUP BY ALL ORDER BY ALL"),
        "coverage": query("""WITH denominator AS (SELECT source_type, count(*) AS products FROM products GROUP BY ALL)
             SELECT p.source_type, e.attribute, e.evidence_type, e.validation_status, d.products AS denominator,
             count(DISTINCT e.product_id) AS raw_covered, count(DISTINCT e.product_id) FILTER (WHERE e.normalized IS NOT NULL) AS normalized_covered,
             d.products - count(DISTINCT e.product_id) FILTER (WHERE e.normalized IS NOT NULL) AS missing
             FROM evidence e JOIN products p USING(product_id) JOIN denominator d USING(source_type)
             GROUP BY p.source_type, e.attribute, e.evidence_type, e.validation_status, d.products ORDER BY ALL"""),
        "essential_field_coverage": query("""WITH wanted(attribute) AS (VALUES ('nominal_size_ft'), ('mounting'),
                ('watts'), ('lumens'), ('cct_k'), ('cri'), ('voltage_v'), ('dimming'), ('actual_dimensions_in'))
            SELECT p.source_type, w.attribute, count(DISTINCT p.product_id) AS denominator,
                count(DISTINCT p.product_id) FILTER (WHERE e.normalized IS NOT NULL AND e.evidence_type <> 'option') AS populated
            FROM products p CROSS JOIN wanted w LEFT JOIN evidence e ON e.product_id = p.product_id AND e.attribute = w.attribute
            GROUP BY p.source_type, w.attribute ORDER BY ALL""")}


def build(dlc_dir, manifest, pilot, gold, output, report_path, *, expected=None, confirmation=()):
    if output.resolve() == report_path.resolve() or any(path.suffix != suffix for path, suffix in ((output, ".duckdb"), (report_path, ".json"))):
        raise ValueError("provide separate .duckdb and .json output paths")
    records = defaultdict(list)
    row_count = dlc_records(dlc_dir, records)
    config_keys = manufacturer_records(manifest, pilot, gold, records)
    link_records(records, confirmation, config_keys)
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as work:
        staged = Path(work) / output.name
        with duckdb.connect(str(staged)) as db:
            db.execute(DDL)
            for table in ("sources", "products", "dlc_listings", "listing_origins", "configurations", "evidence",
                          "product_options", "manufacturer_manifest", "extraction_issues", "source_links", "source_conflicts"):
                if records[table]:
                    frame = pd.DataFrame(item if isinstance(item, dict) else item.model_dump() for item in records[table])
                    db.register("incoming", frame)
                    db.execute(f"INSERT INTO {table} BY NAME SELECT * FROM incoming")
                    db.unregister("incoming")
            report = database_report(db, row_count if expected is None else expected)
        staged.replace(output)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dlc-dir", type=Path, default=DLC)
    parser.add_argument("--manufacturer-manifest", type=Path, default=Path("data/manufacturer_manifest.csv"))
    parser.add_argument("--pilot", type=Path, default=PILOT)
    parser.add_argument("--gold", type=Path, default=Path("data/validation/gold_configurations.csv"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/crossspec.duckdb"))
    parser.add_argument("--report", type=Path, default=Path("data/processed/catalog_coverage.summary.json"))
    parser.add_argument("--expected-dlc-ids", type=int, default=8519)
    parser.add_argument("--confirmed-links", type=Path)
    args = parser.parse_args(argv)
    try:
        report = build(args.dlc_dir, args.manufacturer_manifest, args.pilot, args.gold, args.output, args.report,
                       expected=args.expected_dlc_ids, confirmation=load_json(args.confirmed_links) if args.confirmed_links else ())
    except (OSError, ValueError, KeyError, duckdb.Error) as exc:
        parser.exit(1, f"Catalog build failed: {exc}\n")
    print(f"Reconciled {report['dlc_source_ids']} DLC IDs and loaded {report['counts']['configurations']} pilot configurations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
