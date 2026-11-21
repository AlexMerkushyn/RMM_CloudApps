"""scripts/ops/priority_tickets_survey.py (stage 0.3 of «קריאות שירות»): it must stay read-only and never print ticket text."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ops" / "priority_tickets_survey.py"


@pytest.fixture(scope="module")
def survey():
    spec = importlib.util.spec_from_file_location("priority_tickets_survey", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_shape_hides_every_letter_and_digit(survey):
    s = survey.shape("[14:05] דנה כהן — Dana 050-1234567 dana@example.com")
    assert not any(ch.isdigit() and ch != "9" for ch in s)
    assert "דנה" not in s and "Dana" not in s and "example" not in s and "1234567" not in s
    assert s.startswith("[99:99] אא אא")


def test_header_shapes_only_dated_short_lines(survey):
    html = "<p>[14:05] דנה כהן</p><p>המחשב לא נדלק מאז הבוקר ואני צריכה אותו לעבודה דחוף מאוד</p><br>20/11/2026 משה"
    assert survey.header_shapes(html) == ["[99:99] אא אא", "99/99/9999 אא"]


def test_client_refuses_anything_but_get(survey, monkeypatch):
    from app.services.mail2priority import priority_client, settings_store

    async def fake_settings(db):
        return object()
    monkeypatch.setattr(settings_store, "get_settings", fake_settings)
    monkeypatch.setattr(settings_store, "snapshot_of", lambda row: {"priority_base_url": "https://prio.invalid/odata/test/",
                                                                    "priority_api_user": "u", "priority_api_pass": "p"})
    sent = []
    monkeypatch.setattr(priority_client.PriorityAPIClient, "_request", lambda self, method, path, **kw: sent.append(method) or {"value": []})
    monkeypatch.setattr(survey, "count", lambda op: None)
    c = survey.client()
    assert c._request("GET", "CALLSTATUSES") == {"value": []}
    for method in ("PATCH", "POST", "DELETE", "PUT"):
        with pytest.raises(RuntimeError):
            c._request(method, "DOCUMENTS_Q", body={})
    assert sent == ["GET"]
