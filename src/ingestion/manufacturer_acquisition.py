"""Collect explicitly listed manufacturer specification PDFs into a local pilot."""

import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
from urllib.parse import urljoin, urlsplit

import pymupdf
import requests


INPUT_FIELDS = ("manufacturer", "family", "model", "url", "source_url", "revision", "product_type")
MANIFEST_FIELDS = (*INPUT_FIELDS, "document_id", "retrieved_at", "final_url", "filename", "sha256", "pages", "status", "error")
MAX_BYTES = 25 * 1024 * 1024
TIMEOUT = (8, 25)
SIZE = re.compile(r"\b2\s*(?:['’′]|ft\.?)?\s*[x×]\s*4\s*(?:['’′]|ft\.?)?(?!\d)", re.IGNORECASE)
MOUNT = re.compile(r"recess|lay[\s-]*in|t[\s-]*grid|drop[\s-]*in|ceiling grid", re.IGNORECASE)


class CollectionError(ValueError):
    """The source could not be collected as an accepted pilot PDF."""


def https_host(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port not in (None, 443)):
        raise CollectionError("source requires a standard HTTPS URL without credentials")
    return parts.hostname.lower()


def read_rows(path, required):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or not set(required) <= set(reader.fieldnames):
            raise CollectionError(f"{path.name} does not have the required unique columns")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise CollectionError(f"{path.name} contains a row with the wrong field count")
        return [{field: row[field].strip() for field in required} for row in rows]


class Downloader:
    def __init__(self, session, interval=1.25):
        self.session = session
        self.interval = interval
        self.next_request = 0.0

    def request_pdf(self, url):
        origin = https_host(url)
        for _ in range(4):
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + self.interval
            with self.session.get(url, timeout=TIMEOUT, stream=True, allow_redirects=False) as response:
                status = response.status_code
                if status in {301, 302, 303, 307, 308}:
                    if not response.headers.get("Location"):
                        raise CollectionError("redirect is missing a location")
                    url = urljoin(url, response.headers["Location"])
                    if https_host(url) != origin:
                        raise CollectionError("redirect changes hosts; explicitly review and list the final manufacturer URL")
                    continue
                if status in {408, 429, 500, 502, 503, 504}:
                    retry_after = response.headers.get("Retry-After", "")
                    if retry_after and (not retry_after.isdecimal() or int(retry_after) > 10):
                        raise CollectionError(f"HTTP {status}; server requested a longer or dated retry")
                    self.next_request = max(self.next_request, time.monotonic() + int(retry_after or "0"))
                    raise requests.exceptions.RetryError(f"HTTP {status}")
                if status != 200:
                    raise CollectionError(f"HTTP {status}")
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type not in {"", "application/pdf", "application/octet-stream", "binary/octet-stream"}:
                    raise CollectionError(f"unexpected HTTP content type {content_type}")
                data = bytearray()
                for chunk in response.iter_content(chunk_size=65536):
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise CollectionError("PDF exceeds the download size limit")
                return bytes(data), url
        raise CollectionError("too many redirects")

    def download(self, url):
        for attempt in range(3):
            try:
                return self.request_pdf(url)
            except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError,
                    requests.exceptions.RetryError) as exc:
                if attempt == 2:
                    reason = str(exc) if isinstance(exc, requests.exceptions.RetryError) else type(exc).__name__
                    raise CollectionError(f"request failed after 3 attempts ({reason})") from exc
                self.next_request = max(self.next_request, time.monotonic() + 2 ** attempt)
            except requests.RequestException as exc:
                raise CollectionError(f"request failed ({type(exc).__name__})") from exc


def validate_pdf(data, model):
    if not data.startswith(b"%PDF-"):
        raise CollectionError("response lacks a PDF signature")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or not document.page_count or document.is_repaired:
                raise CollectionError("PDF is encrypted, empty or requires structural repair")
            pages = document.page_count
            text = "\n".join(page.get_text() for page in document)
    except (RuntimeError, pymupdf.FileDataError) as exc:
        raise CollectionError("PDF is unreadable") from exc
    if not (re.search(r"\bLED\b", text, re.I) and re.search(r"\btroffers?\b", text, re.I)
            and SIZE.search(text) and MOUNT.search(text)):
        raise CollectionError("PDF lacks text evidence for a recessed 2 × 4 ft LED troffer")
    model_tokens = re.findall(r"[a-z0-9]+", model.casefold())
    model_pattern = r"[\W_]*".join(model_tokens)
    if not model_pattern or not re.search(rf"(?<![a-z0-9]){model_pattern}(?![a-z0-9])", text, re.I):
        raise CollectionError("declared model is absent from the PDF text")
    return pages


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
    try:
        staged.write_bytes(data)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def write_manifest(path, rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    atomic_write(path, stream.getvalue().encode("utf-8"))


def current_entry(history, candidate):
    return next((row for row in reversed(history) if row["url"] == candidate["url"]
                 and row["manufacturer"] == candidate["manufacturer"] and row["model"] == candidate["model"]
                 and row["status"] in {"included", "duplicate"}), None)


def collect(sources, output_dir, manifest, summary_path, downloader, *, refresh=False):
    if len({path.resolve() for path in (sources, manifest, summary_path)}) != 3:
        raise CollectionError("source list, manifest and summary must be separate files")
    manifest.parent.mkdir(parents=True, exist_ok=True)
    lock = manifest.with_suffix(manifest.suffix + ".import.lock")
    try:
        with lock.open("x", encoding="utf-8"):
            pass
    except FileExistsError as exc:
        raise CollectionError("manifest is locked by another collection run") from exc
    try:
        return _collect_sources(sources, output_dir, manifest, summary_path, downloader, refresh)
    finally:
        lock.unlink()


def _collect_sources(sources, output_dir, manifest, summary_path, downloader, refresh):
    candidates = read_rows(sources, INPUT_FIELDS)
    if not candidates:
        raise CollectionError("source list is empty")
    history = read_rows(manifest, MANIFEST_FIELDS) if manifest.exists() else []
    attempts = []
    for candidate in candidates:
        attempt = {**dict.fromkeys(MANIFEST_FIELDS, ""), **candidate}
        previous = current_entry(history, candidate)
        try:
            if any(not candidate[field] for field in ("manufacturer", "family", "model", "source_url", "url")):
                raise CollectionError("manufacturer, family, model and both source URLs are required")
            if candidate["product_type"] not in {"fixed", "selectable", "mixed", "unknown"}:
                raise CollectionError("unsupported product_type")
            https_host(candidate["url"])
            https_host(candidate["source_url"])
            if previous and not refresh:
                digest = previous["sha256"]
                if re.fullmatch(r"[0-9a-f]{64}", digest) and previous["filename"] == f"{digest}.pdf":
                    cached = output_dir / previous["filename"]
                    if cached.is_file() and sha256(cached.read_bytes()).hexdigest() == digest:
                        attempts.append({**previous, "result": "cached"})
                        continue
            data, final_url = downloader.download(candidate["url"])
            pages = validate_pdf(data, candidate["model"])
            digest = sha256(data).hexdigest()
            filename = f"{digest}.pdf"
            destination = output_dir / filename
            if destination.exists():
                if sha256(destination.read_bytes()).hexdigest() != digest:
                    raise CollectionError("archive checksum mismatch at the expected output filename")
            else:
                atomic_write(destination, data)
            attempt.update(document_id=f"pdf-{digest}", sha256=digest, filename=filename, pages=str(pages),
                           final_url=final_url, retrieved_at=datetime.now(timezone.utc).isoformat())
            if previous and previous["sha256"] == digest:
                attempts.append({**previous, "result": "verified"})
                continue
            if previous:
                previous["status"] = "superseded"
            existed = any(row["sha256"] == digest and row["status"] in {"included", "duplicate"} for row in history)
            attempt["status"] = "duplicate" if existed else "included"
        except (CollectionError, OSError, ValueError) as exc:
            attempt.update(status="rejected", error=str(exc), retrieved_at=datetime.now(timezone.utc).isoformat())
        history.append(attempt)
        attempts.append({**attempt, "result": attempt["status"]})
        write_manifest(manifest, history)

    accepted = [row for row in attempts if row["result"] != "rejected"]
    report = {"requests_listed": len(candidates), "failed": len(attempts) - len(accepted),
              "distinct_pdfs": len({row["sha256"] for row in accepted}),
              "manufacturers": sorted({row["manufacturer"] for row in accepted}),
              "product_types": sorted({row["product_type"] for row in accepted}), "attempts": attempts}
    atomic_write(summary_path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=Path("data/manufacturer_sources.csv"))
    parser.add_argument("--pdf-dir", type=Path, default=Path("data/raw/manufacturers"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manufacturer_manifest.csv"))
    parser.add_argument("--summary", type=Path, default=Path("data/processed/manufacturer_collection.summary.json"))
    parser.add_argument("--refresh", action="store_true", help="check listed URLs for revised bytes")
    args = parser.parse_args(argv)
    try:
        with requests.Session() as session:
            report = collect(args.sources, args.pdf_dir, args.manifest, args.summary, Downloader(session), refresh=args.refresh)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"Collection failed: {exc}\n")
    print(f"Verified {report['distinct_pdfs']} distinct PDFs from {len(report['manufacturers'])} manufacturers; "
          f"{report['failed']} of {report['requests_listed']} listed sources failed.")
    return int(bool(report["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
