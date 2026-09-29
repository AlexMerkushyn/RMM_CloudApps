"""Attachments: body parts are not attached; extension restriction from settings."""
from email.message import EmailMessage

from imap_tools import MailMessage

from app.models.mail2priority import Mail2PriorityEmail as ProcessedEmail
from app.schemas.mail2priority import SettingsIn
from app.services.mail2priority.mail_worker import MessageProcessor, collect_attachments, parse_allowed_extensions
from tests.test_m2p_worker import ALEX, FakeClient, FakeMailbox, db  # noqa: F401 — db fixture


def outlook_msg(extra_files=(("W7-sample.vmx", "application", "octet-stream"),
                             ("report.pdf", "application", "pdf"))) -> MailMessage:
    """Outlook-style email: signature image image001.jpg inside the HTML (cid) + regular attachments."""
    m = EmailMessage()
    m["From"] = "Alex <alex.tester@example.com>"
    m["To"] = "support@cloudapps.co.il"
    m["Subject"] = "קריאת שירות 01"
    m["Message-ID"] = "<sig@test>"
    m.set_content("text")
    m.add_alternative('<p>שלום</p><p><img src="cid:image001.jpg@01DC3100.5E6A2B50"></p>', subtype="html")
    html_part = m.get_payload()[1]
    html_part.add_related(b"J" * 35000, maintype="image", subtype="jpeg",
                          cid="<image001.jpg@01DC3100.5E6A2B50>", filename="image001.jpg", disposition="inline")
    for name, maintype, subtype in extra_files:
        m.add_attachment(b"D" * 500, maintype=maintype, subtype=subtype, filename=name)
    msg = MailMessage.from_bytes(m.as_bytes())
    msg.__dict__["uid"] = "5"
    return msg


def test_signature_image_referenced_by_cid_is_not_attached():
    names = [a.filename for a in collect_attachments(outlook_msg(), [])]
    assert names == ["W7-sample.vmx", "report.pdf"]      # image001.jpg (35 KB) is part of the signature


def test_inline_image_with_content_id_not_referenced_is_body_part():
    m = EmailMessage()
    m["From"] = "a@b.c"
    m["Subject"] = "x"
    m.set_content("text")
    m.add_attachment(b"S" * 40000, maintype="image", subtype="png", filename="image002.png",
                     disposition="inline", cid="<image002.png@01DC>")
    m.add_attachment(b"P" * 40000, maintype="image", subtype="jpeg", filename="photo.jpg")
    names = [a.filename for a in collect_attachments(MailMessage.from_bytes(m.as_bytes()), [])]
    assert names == ["photo.jpg"]


def test_allowed_extensions_filter_and_note():
    log, notes = [], []
    atts = collect_attachments(outlook_msg(), log, {"pdf", "docx"}, notes)
    assert [a.filename for a in atts] == ["report.pdf"]
    assert notes == ["הקובץ W7-sample.vmx לא צורף — סיומת לא מותרת"]
    assert ".vmx" in log[0]


def test_octet_stream_gets_mime_by_extension():
    msg = outlook_msg(extra_files=(("scan.pdf", "application", "octet-stream"),))
    att = collect_attachments(msg, [])[0]
    assert att.content_type == "application/pdf"
    assert att.data_uri.startswith("data:application/pdf;base64,")


def test_parse_allowed_extensions():
    assert parse_allowed_extensions(" PDF, .docx;*.JPG  jpg\npng, bad-ext!, ") == ["pdf", "docx", "jpg", "png"]
    assert parse_allowed_extensions("") == []


def test_settings_validation():
    s = SettingsIn(attachments_restrict_enabled=True, attachments_allowed_ext=".PDF, jpg")
    assert s.attachments_allowed_ext == "pdf, jpg"
    try:
        SettingsIn(attachments_restrict_enabled=True, attachments_allowed_ext=" , ")
    except ValueError as exc:
        assert "סיומת" in str(exc)
    else:
        raise AssertionError("validation error expected")
    assert SettingsIn(attachments_restrict_enabled=False, attachments_allowed_ext="").attachments_allowed_ext == ""


def test_processor_records_skipped_file_in_journal(db):  # noqa: F811
    client = FakeClient([ALEX])
    MessageProcessor(FakeMailbox(), client, db, "INBOX", [], allowed_ext={"pdf"}).process(outlook_msg())
    rec = db.query(ProcessedEmail).one()
    assert rec.action == "ticket_created"
    assert [a.filename for _, atts in client.attachments for a in atts] == ["report.pdf"]
    assert rec.error == "הקובץ W7-sample.vmx לא צורף — סיומת לא מותרת"


def test_size_limit_default_5mb_and_configurable(db):  # noqa: F811
    from app.services.mail2priority.mail_worker import DEFAULT_MAX_ATTACHMENT_MB, MAX_ATTACHMENT_BYTES
    assert DEFAULT_MAX_ATTACHMENT_MB == 5 and MAX_ATTACHMENT_BYTES == 5 * 1024 * 1024

    m = EmailMessage()
    m["From"] = "Alex <alex.tester@example.com>"
    m["Subject"] = "big"
    m["Message-ID"] = "<big@test>"
    m.set_content("text")
    m.add_attachment(b"B" * (3 * 1024 * 1024), maintype="application", subtype="pdf", filename="big.pdf")
    m.add_attachment(b"s" * 100, maintype="application", subtype="pdf", filename="small.pdf")
    msg = MailMessage.from_bytes(m.as_bytes())
    msg.__dict__["uid"] = "9"

    assert [a.filename for a in collect_attachments(msg, [])] == ["big.pdf", "small.pdf"]   # 3 MB < 5 MB

    log, notes = [], []
    atts = collect_attachments(msg, log, notes=notes, max_bytes=2 * 1024 * 1024)
    assert [a.filename for a in atts] == ["small.pdf"]
    assert notes == ["הקובץ big.pdf לא צורף — 3.0 MB, מעל 2 MB"]

    client = FakeClient([ALEX])
    MessageProcessor(FakeMailbox(), client, db, "INBOX", [], max_attachment_bytes=1024 * 1024).process(msg)
    rec = db.query(ProcessedEmail).one()
    assert [a.filename for _, atts in client.attachments for a in atts] == ["small.pdf"]
    assert "big.pdf" in rec.error


def test_settings_size_limit_validation():
    import pytest
    assert SettingsIn().attachments_max_mb == 5
    assert SettingsIn(attachments_max_mb=20).attachments_max_mb == 20
    with pytest.raises(ValueError):
        SettingsIn(attachments_max_mb=0)
