"""Report snapshots and the PDF (spec §6, §7, §9.6, Session 8).

The PDF endpoint renders only the stored snapshot: it never recalculates, so new data after generation does not
change the file. Snapshots expire after 24 hours. Every PDF value is the snapshot value formatted with the shared
backend formatting (which mirrors the frontend).
"""

import io
import json
import re

import pytest
from pypdf import PdfReader
from sqlalchemy import func, select

from app.core import texts
from app.core.formatting import (
    fmt_count,
    fmt_kwh,
    fmt_long_date,
    fmt_loss_jod,
    fmt_pct,
    fmt_signed_kwh,
    fmt_signed_pct,
)
from app.db.models import ReportSnapshot, User
from app.services import pdf_report
from app.services.pdf_report import data_table, render_flowables
from tests.conftest import login
from tests.test_api_inspections import photo, post


def generate(client, headers, body=None):
    r = client.post("/api/reports/generate", headers=headers, json=body or {"period": 30})
    assert r.status_code == 200, r.text
    return r.json()


def pdf_text(content: bytes) -> tuple[str, int]:
    reader = PdfReader(io.BytesIO(content))
    pages = [p.extract_text() for p in reader.pages]
    return "\n".join(pages), len(pages)


def get_pdf(client, headers, snapshot_id):
    return client.get(f"/api/reports/{snapshot_id}/pdf", headers=headers)


def snapshot_count(client) -> int:
    with client.app.state.session_factory() as db:
        return db.scalar(select(func.count()).select_from(ReportSnapshot))


def test_generate_stores_the_report_as_snapshot(client, auth):
    b = generate(client, auth)
    with client.app.state.session_factory() as db:
        row = db.get(ReportSnapshot, b["snapshot_id"])
        assert row is not None and row.user_id == 1
        assert json.loads(row.payload_json) == b  # the stored payload is exactly the report on screen


def test_pdf_download_headers_and_file_name(client, auth):
    b = generate(client, auth)
    r = get_pdf(client, auth, b["snapshot_id"])
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == 'attachment; filename="SolarGuard_Report_2026-11-08_2026-12-07.pdf"'
    assert r.content.startswith(b"%PDF")
    reader = PdfReader(io.BytesIO(r.content))
    box = reader.pages[0].mediabox
    assert (round(float(box.width)), round(float(box.height))) == (595, 842)  # A4 portrait
    assert reader.metadata.title == "Solar Energy System Report"


@pytest.mark.parametrize("body", [{"period": 30}, {"period": 60}, {"period": 90}, {"from": "2026-11-20", "to": "2026-12-05"}])
def test_every_pdf_value_matches_the_snapshot(client, auth, body):
    b = generate(client, auth, body)
    text, pages = pdf_text(get_pdf(client, auth, b["snapshot_id"]).content)
    flat = re.sub(r"\s+", " ", text)
    e = b["energy_production"]
    a = b["analysis_results"]["anomaly_detection"]
    counts = b["analysis_results"]["image_classification"]["counts"]
    loss = b["losses_and_recommendations"]
    expected_strings = [
        "SolarGuard", "Solar Energy System Report", "System Performance and Analysis",
        "Solar Panel Monitoring System",
        f"{fmt_long_date(b['period']['start'])} – {fmt_long_date(b['period']['end'])}",
        "Dec 7, 2026, 10:30 AM (Asia/Amman)", "Generated Dec 7, 2026",
        f"Expected Energy {fmt_kwh(e['expected_kwh'])}",
        f"Actual Energy {fmt_kwh(e['actual_kwh'])}",
        f"Production Difference {fmt_signed_kwh(e['actual_kwh'] - e['expected_kwh'])}",
        f"Performance Change {fmt_signed_pct((e['actual_kwh'] - e['expected_kwh']) / e['expected_kwh'] * 100)}",
        f"System Status {a['system_status']}",
        f"Anomalies Detected {fmt_count(a['total_detected_cases'])}",
        f"Average Performance Drop {fmt_pct(a['average_performance_drop_pct'])}",
        *[f"{cls} {fmt_count(counts[cls])}" for cls in texts.CLASS_NAMES],
        f"Total Images {fmt_count(sum(counts.values()))}",
        f"Financial Loss {fmt_loss_jod(loss['financial_loss_jod'])}",
        f"Most Common Diagnosis {loss['most_frequent_diagnosis']}",
        f"Recommendation {loss['recommendation']}",
        f"Page 1 of {pages}",
        "System Capacity 8.80 kWp (16 panels)", "Electricity Tariff Subsidized (0.072 JOD/kWh)",
    ]
    for s in expected_strings:
        assert s in flat, f"missing in PDF: {s!r}"
    for chart_word in ("chart", "graph"):
        assert chart_word not in flat.lower()  # tables only


def test_pdf_is_rendered_from_the_snapshot_never_recalculated(client, auth):
    b = generate(client, auth)
    before = pdf_text(get_pdf(client, auth, b["snapshot_id"]).content)[0]
    # New data after generation: four Dusty analyses and a different capacity and tariff
    for i in range(1, 5):
        post(client, auth, f"Dusty {i}.jpeg", photo(f"Dusty {i}.jpeg"))
    r = client.put("/api/settings/system", headers=auth, json={"panel_count": 32, "location": "Irbid, Jordan", "tariff_type": "Non-Subsidized"})
    assert r.status_code == 200
    after = pdf_text(get_pdf(client, auth, b["snapshot_id"]).content)[0]
    assert after == before
    assert f"Dusty {b['analysis_results']['image_classification']['counts']['Dusty']}" in re.sub(r"\s+", " ", after)
    # a new report does see the new data
    fresh = generate(client, auth)
    assert fresh["analysis_results"]["image_classification"]["counts"]["Dusty"] == 5
    assert fresh["snapshot_id"] != b["snapshot_id"]


def test_snapshot_expires_after_24_hours(client, auth, clock):
    b = generate(client, auth)
    clock.advance(hours=24)
    auth = login(client)  # the 8-hour login session ended meanwhile; the snapshot lifetime is separate
    assert get_pdf(client, auth, b["snapshot_id"]).status_code == 200  # exactly 24 hours: still valid
    clock.advance(seconds=1)
    r = get_pdf(client, auth, b["snapshot_id"])
    assert r.status_code == 410 and r.json()["detail"] == "This report has expired. Please generate it again."
    assert snapshot_count(client) == 0  # the expired snapshot is deleted
    r = get_pdf(client, auth, b["snapshot_id"])
    assert r.status_code == 404 and r.json()["detail"] == texts.MSG_REPORT_NOT_FOUND


def test_generating_purges_expired_snapshots(client, auth, clock):
    old = generate(client, auth)
    clock.advance(hours=23)
    auth = login(client)
    recent = generate(client, auth)
    assert snapshot_count(client) == 2
    clock.advance(hours=1, seconds=1)  # old is now 24 h + 1 s old, recent 1 h + 1 s
    newest = generate(client, auth)
    with client.app.state.session_factory() as db:
        ids = set(db.scalars(select(ReportSnapshot.id)))
    assert ids == {recent["snapshot_id"], newest["snapshot_id"]}
    assert old["snapshot_id"] not in ids


def test_empty_report_stores_no_snapshot(client, auth):
    b = generate(client, auth, {"from": "2025-01-01", "to": "2025-01-31"})
    assert b["empty"] is True and b["snapshot_id"] is None
    assert snapshot_count(client) == 0


def test_pdf_needs_login_and_ownership(client, auth):
    b = generate(client, auth)
    assert client.get(f"/api/reports/{b['snapshot_id']}/pdf").status_code == 401
    assert get_pdf(client, auth, "00000000-0000-0000-0000-000000000000").status_code == 404
    with client.app.state.session_factory() as db:  # a snapshot of another user is not served
        other = User(email="other@example.com", password_hash="x", name="Other", created_at=db.get(ReportSnapshot, b["snapshot_id"]).created_at)
        db.add(other)
        db.flush()
        db.get(ReportSnapshot, b["snapshot_id"]).user_id = other.id
        db.commit()
    r = get_pdf(client, auth, b["snapshot_id"])
    assert r.status_code == 404 and r.json()["detail"] == texts.MSG_REPORT_NOT_FOUND


def test_render_failure_answers_the_pdf_message(client, auth, monkeypatch):
    b = generate(client, auth)

    def boom(*_a, **_k):
        raise RuntimeError("renderer broke")

    monkeypatch.setattr("app.api.reports.render_report_pdf", boom)
    r = get_pdf(client, auth, b["snapshot_id"])
    assert r.status_code == 500 and r.json()["detail"] == "Failed to generate the PDF. Please try again."


def test_long_tables_continue_on_new_pages_with_repeated_headers():
    """Pagination of the report building blocks: a long table splits by row, repeats its header row on every
    page, and every page carries the footer with "Page X of Y"."""
    rows = [[f"Row {i:03d}", f"{i:,}.00 kWh"] for i in range(1, 161)]
    content = render_flowables([data_table(["Metric", "Value"], rows, [250, 250])], "Dec 7, 2026")
    reader = PdfReader(io.BytesIO(content))
    total = len(reader.pages)
    assert total >= 3
    seen = []
    for n, page in enumerate(reader.pages, start=1):
        t = page.extract_text()
        assert "Metric" in t and "Value" in t  # header row repeated
        assert f"Page {n} of {total}" in t
        assert "SolarGuard" in t and "Generated Dec 7, 2026" in t
        seen += re.findall(r"Row (\d{3})", t)
    assert seen == [f"{i:03d}" for i in range(1, 161)]  # every row once, in order, none cut or lost


def test_long_text_wraps_inside_its_cell():
    long_text = "Arrange an inspection by a qualified technician. " * 12
    content = render_flowables([data_table(["Metric", "Value"], [["Recommendation", long_text]], [150, 350])], "Dec 7, 2026")
    text = re.sub(r"\s+", " ", PdfReader(io.BytesIO(content)).pages[0].extract_text())
    assert text.count("Arrange an inspection by a qualified technician.") == 12


def test_pdf_handles_missing_values_as_na(client, auth):
    b = generate(client, auth)
    b["energy_production"] = {k: None for k in b["energy_production"]}
    b["analysis_results"]["anomaly_detection"] = {"total_detected_cases": None, "average_performance_drop_pct": None, "system_status": None}
    b["losses_and_recommendations"] = {"financial_loss_jod": None, "most_frequent_diagnosis": None, "recommendation": None}
    text = re.sub(r"\s+", " ", pdf_text(pdf_report.render_report_pdf(b, client.app.state.config.timezone))[0])
    for label in ("Expected Energy", "Production Difference", "Performance Change", "System Status", "Financial Loss", "Recommendation"):
        assert f"{label} N/A" in text


def test_performance_change_and_colours():
    assert pdf_report.performance_change_pct(100.0, 107.7) == pytest.approx(7.7)
    assert pdf_report.performance_change_pct(100.0, 90.0) == pytest.approx(-10.0)
    assert pdf_report.performance_change_pct(0.0, 5.0) is None
    assert pdf_report.performance_change_pct(None, 5.0) is None
