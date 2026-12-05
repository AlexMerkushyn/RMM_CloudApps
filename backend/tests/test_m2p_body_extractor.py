"""Tests for extracting clean email text and the ticket entry format."""
from datetime import datetime
from email.message import EmailMessage

from app.services.mail2priority.body_extractor import (
    TZ, extract_body_text, extract_thread_text, format_ticket_entry, priority_escape, received_at, with_thread,
)

# Gmail reply quoting an Outlook email with a signature (based on ticket SC26000043)
GMAIL_REPLY = """<div dir="ltr"><div dir="auto">עדיין יש בעיה בבקשה לחזור </div><br>
<div class="gmail_quote gmail_quote_container"><div dir="ltr" class="gmail_attr">ה׳, 24 בספט׳ 2026, 21:24 Alex Tester &lt;<a href="mailto:Alex.Tester@example.com">Alex.Tester@example.com</a>&gt;:<br></div>
<blockquote class="gmail_quote"><div class="WordSection1"><p class="MsoNormal">השב למייל</p>
<p class="MsoNormal"><i>בברכה</i>,</p><p class="MsoNormal">אלכס בודק</p>
<p><a href="http://www.cloudapps.co.il/">www.cloudapps.co.il</a></p>
<div><p class="MsoNormal"><b>From:</b> Alex Tester &lt;alex.tester@example.com&gt;<br><b>Sent:</b> Thursday</p></div>
</div></blockquote></div></div>"""

OUTLOOK_REPLY = """<html><body><div class="WordSection1">
<p class="MsoNormal" dir="RTL"><span style="font-size:14pt;color:#1F497D">המחשב לא נדלק מהבוקר.</span></p>
<p class="MsoNormal" dir="RTL"><span>אפשר טכנאי?</span></p>
<p class="MsoNormal">&nbsp;</p>
<p class="MsoNormal" dir="RTL"><b>בברכה,</b></p>
<p class="MsoNormal">דנה כהן | מנהלת משרד | 050-1234567</p>
<img src="cid:logo001.png">
<div style="border:none;border-top:solid #E1E1E1 1.0pt;padding:3.0pt 0cm 0cm 0cm">
<p class="MsoNormal"><b>From:</b> Support &lt;support@cloudapps.co.il&gt;<br><b>Sent:</b> Monday</p></div>
<p class="MsoNormal">old quoted text</p>
</div></body></html>"""

OUTLOOK_WEB = """<div style="font-family:Calibri">Please call me back</div>
<div id="Signature"><div>John Smith</div><div>ACME Ltd</div></div>
<hr style="display:inline-block;width:98%" tabindex="-1">
<div id="divRplyFwdMsg" dir="ltr"><b>From:</b> Support</div><div>quoted</div>"""


def test_gmail_reply_keeps_only_new_text():
    assert extract_body_text(GMAIL_REPLY, None) == "עדיין יש בעיה בבקשה לחזור"


def test_outlook_reply_cuts_signature_and_quote():
    assert extract_body_text(OUTLOOK_REPLY, None) == "המחשב לא נדלק מהבוקר.\nאפשר טכנאי?"


def test_outlook_web_signature_block():
    assert extract_body_text(OUTLOOK_WEB, None) == "Please call me back"


def test_plain_text_reply_and_mobile_signature():
    text = "Printer is jammed again.\n\nSent from my iPhone\n\nOn Mon, Sep 21, 2026 at 10:00 Support <s@x.com> wrote:\n> old"
    assert extract_body_text(None, text) == "Printer is jammed again."


def test_plain_text_dash_signature():
    assert extract_body_text(None, "Need help\n-- \nBob\nACME") == "Need help"


def test_hebrew_plain_quote_header():
    text = "תודה, עובד עכשיו\n\nבתאריך יום ב׳, 21 בספט׳ 2026 ב-10:00 מאת Support <s@x.com>‏ כתב:\n> ישן"
    assert extract_body_text(None, text) == "תודה, עובד עכשיו"


def test_forward_keeps_forwarded_content():
    text = "See below\n\nFrom: Client <c@x.com>\nSubject: server down\n\nServer is down since 8:00"
    out = extract_body_text(None, text, subject="FW: server down")
    assert "Server is down since 8:00" in out


def test_quote_only_message_falls_back():
    assert "just quoted" in extract_body_text(None, "> just quoted")


def test_priority_escape_non_cp1255():
    assert priority_escape("שלום \u041f\u0440\u0438\u0432\u0435\u0442 <b> 😀") == (
        "שלום &#1055;&#1088;&#1080;&#1074;&#1077;&#1090; &lt;b&gt; &#128512;"
    )


def test_format_ticket_entry():
    when = datetime(2026, 7, 20, 9, 55, 58, tzinfo=TZ)
    out = format_ticket_entry("משה כהן", when, "טיפול מעבדה 2\nשורה שנייה")
    assert out == (
        '<div style="color: #ff0000;">'
        "<p>------------------------- משה כהן 20/07/2026 09:55:58 -------------------------</p>"
        "<p>טיפול מעבדה 2<br>שורה שנייה</p>"
        "<p>___________________________</p></div>"
    )


def test_received_at_prefers_top_received_header():
    m = EmailMessage()
    m["Received"] = "from mx by exchange; Mon, 20 Jul 2026 06:55:58 +0000"
    m["Received"] = "from client by mx; Mon, 20 Jul 2026 06:50:00 +0000"
    m["Date"] = "Mon, 20 Jul 2026 09:40:00 +0300"
    assert received_at(m).strftime("%d/%m/%Y %H:%M:%S") == "20/07/2026 09:55:58"


def test_thread_text_of_a_new_ticket():
    """owner 2026-12-04: the quoted correspondence under the new text — Gmail, Outlook desktop / web, plain text; none for a forward."""
    g = extract_thread_text(GMAIL_REPLY, None)
    assert g.startswith("ה׳, 24 בספט׳ 2026, 21:24 Alex Tester") and "השב למייל" in g and "From: Alex Tester" in g
    assert extract_thread_text(OUTLOOK_REPLY, None) == "From: Support <support@cloudapps.co.il>\nSent: Monday\nold quoted text"
    assert extract_thread_text(OUTLOOK_WEB, None) == "From: Support\nquoted"
    plain = extract_thread_text(None, "Ok\n\nOn Mon, Tech <t@x.com> wrote:\n> one\n>> two\n> ____________________\n> end")
    assert plain == "On Mon, Tech <t@x.com> wrote:\none\ntwo\n———\nend"
    assert extract_thread_text(None, "no quote here") == ""
    assert extract_thread_text(GMAIL_REPLY, None, "Fwd: printer") == ""
    assert extract_thread_text(None, "x\nFrom: a\n" + "y\n" * 30000).endswith("(ההתכתבות קוצרה)")
    assert with_thread("new", "") == "new"
    assert with_thread("new", "old") == "new\n\n——— ההתכתבות הקודמת (מתוך המייל) ———\nold"
