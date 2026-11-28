import csv
from hashlib import sha256
from unittest.mock import Mock

import pymupdf
import pytest
import requests

from src.ingestion import manufacturer_acquisition as acquisition


def pdf(text="2' x 4' LED recessed troffer T-24"):
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 40), text)
        return document.tobytes()


def response(data=b"", status=200, content_type="application/pdf", **headers):
    result = Mock(status_code=status, headers={"Content-Type": content_type, **headers})
    result.iter_content.return_value = [data]
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    return result


def collect(tmp_path, session, urls, *, refresh=False):
    source = tmp_path / "urls.csv"
    with source.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(acquisition.INPUT_FIELDS)
        for url in urls:
            writer.writerow(["Fixture Co", "Synthetic", "T-24", url, "https://fixtures.invalid/product", "", "fixed"])
    return acquisition.collect(source, tmp_path / "pdfs", tmp_path / "manifest.csv", tmp_path / "summary.json",
                               acquisition.Downloader(session, interval=0), refresh=refresh)


def test_deduplicates_bytes_and_retains_both_source_references(tmp_path):
    data = pdf()
    urls = ["https://fixtures.invalid/item.pdf", "https://fixtures.invalid/mirror.pdf"]
    session = Mock()
    session.get.side_effect = [response(data), response(data)]
    result = collect(tmp_path, session, urls)
    assert result["distinct_pdfs"] == 1 and result["failed"] == 0
    assert [item["result"] for item in result["attempts"]] == ["included", "duplicate"]
    assert [item["url"] for item in result["attempts"]] == urls
    path, = (tmp_path / "pdfs").iterdir()
    assert path.name == f"{sha256(data).hexdigest()}.pdf" and path.read_bytes() == data
    result = collect(tmp_path, session, urls)
    assert [item["result"] for item in result["attempts"]] == ["cached", "cached"]
    assert session.get.call_count == 2


@pytest.mark.parametrize(("body", "expected"), [
    (b"not a PDF", "signature"),
    (b"%PDF-1.7\nnot a PDF", "unreadable"),
    (None, "lacks text evidence"),
])
def test_rejects_invalid_or_unrelated_pdfs(tmp_path, body, expected):
    session = Mock()
    session.get.return_value = response(body if body is not None else pdf("2x4 LED surface luminaire T-24"))
    result = collect(tmp_path, session, ["https://fixtures.invalid/item.pdf"])
    assert result["failed"] == 1 and expected in result["attempts"][0]["error"]
    assert not (tmp_path / "pdfs").exists()


def test_retries_timeouts_and_logs_permanent_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(acquisition.time, "sleep", lambda _: None)
    session = Mock()
    session.get.side_effect = [requests.Timeout(), response(status=503), response(status=503), response(status=403)]
    result = collect(tmp_path, session, ["https://fixtures.invalid/slow", "https://fixtures.invalid/denied"])
    assert [item["error"] for item in result["attempts"]] == ["request failed after 3 attempts (HTTP 503)", "HTTP 403"]
    assert session.get.call_count == 4
    assert all(call.kwargs["timeout"] == acquisition.TIMEOUT for call in session.get.call_args_list)


def test_refresh_preserves_previous_bytes_and_revision_history(tmp_path):
    url = ["https://fixtures.invalid/item.pdf"]
    session = Mock()
    session.get.side_effect = [response(pdf()), response(pdf("2x4 LED recessed troffer T-24 revised"))]
    collect(tmp_path, session, url)
    collect(tmp_path, session, url, refresh=True)
    with (tmp_path / "manifest.csv").open(encoding="utf-8", newline="") as stream:
        revisions = list(csv.DictReader(stream))
    assert [row["status"] for row in revisions] == ["superseded", "included"]
    assert len({row["document_id"] for row in revisions}) == 2
    assert all((tmp_path / "pdfs" / row["filename"]).is_file() for row in revisions)


def test_rejects_unlisted_redirect_host(tmp_path):
    session = Mock()
    session.get.return_value = response(status=302, Location="https://unlisted.invalid/item.pdf")
    result = collect(tmp_path, session, ["https://fixtures.invalid/item.pdf"])
    assert "changes hosts" in result["attempts"][0]["error"]
    assert session.get.call_count == 1


def test_model_match_does_not_accept_a_longer_identifier():
    with pytest.raises(acquisition.CollectionError, match="declared model is absent"):
        acquisition.validate_pdf(pdf("2x4 LED recessed troffer T-240"), "T-24")


def test_preserves_manifest_when_another_run_has_the_lock(tmp_path):
    (tmp_path / "manifest.csv.import.lock").touch()
    session = Mock()
    with pytest.raises(acquisition.CollectionError, match="manifest is locked"):
        collect(tmp_path, session, ["https://fixtures.invalid/item.pdf"])
    session.get.assert_not_called()
    assert (tmp_path / "manifest.csv.import.lock").exists()
