"""
WhatsApp providers behind one interface (synchronous httpx, used only from Celery and the test buttons).

meta       WhatsApp Business Cloud API (graph.facebook.com): webhook only; X-Hub-Signature-256 with the app secret
green      Green-API (green-api.com): webhook or polling (receiveNotification) — polling needs no public address
simulator  no network: outgoing messages are only written to the log (the portal's «סימולטור» tab)

Incoming messages are parsed into `Incoming`; delivery reports into `Delivery`.
"""
import base64
import hashlib
import hmac
import logging
import mimetypes
from dataclasses import dataclass, field
from typing import Optional

import httpx

log = logging.getLogger(__name__)
TIMEOUT = 20.0


class ProviderError(Exception):
    def __init__(self, message: str, transient: bool = False):
        super().__init__(message)
        self.transient = transient


@dataclass
class Incoming:
    message_id: str
    phone: str                      # digits only, international (9725…)
    kind: str                       # text | image | document | audio | video | sticker | location | other
    text: Optional[str] = None
    media: Optional[dict] = None    # {"id"|"url", "mime", "filename", "size"}
    profile_name: Optional[str] = None
    raw: dict = field(default_factory=dict)


@dataclass
class Delivery:
    message_id: str
    status: str                     # sent | delivered | read | failed
    error: Optional[str] = None


@dataclass
class Sent:
    message_id: Optional[str]


def digits(phone: str) -> str:
    return "".join(ch for ch in str(phone or "") if ch.isdigit())


def _err(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            e = data.get("error")
            if isinstance(e, dict):
                return f"HTTP {resp.status_code}: {e.get('message') or e}"[:500]
            if data.get("message"):
                return f"HTTP {resp.status_code}: {data['message']}"[:500]
    except ValueError:
        pass
    return f"HTTP {resp.status_code}: {resp.text[:300]}"


class Provider:
    name = "base"
    supports_polling = False

    def send_text(self, to: str, text: str) -> Sent: raise NotImplementedError

    def send_buttons(self, to: str, text: str, buttons: list[tuple[str, str]]) -> Sent:
        """A message with choices [(id, title)]; the customer's tap comes back as a text message with the id.
        Raises ProviderError / NotImplementedError when the provider cannot — the engine then sends plain text."""
        raise NotImplementedError

    def send_image(self, to: str, data: bytes, mime: str, filename: str, caption: str = "") -> Sent: raise NotImplementedError

    def send_document(self, to: str, data: bytes, mime: str, filename: str, caption: str = "") -> Sent:
        raise NotImplementedError

    def send_template(self, to: str, name: str, language: str, params: list[str]) -> Sent:
        """An approved template (Meta: needed outside the 24-hour window, «בוט טכנאים»); only Meta and the simulator."""
        raise ProviderError("הספק לא תומך בתבניות")

    def download(self, media: dict) -> tuple[bytes, str]: raise NotImplementedError
    def check(self) -> dict: raise NotImplementedError
    def poll(self, limit: int = 20) -> list: return []
    def close(self) -> None: pass


class SimulatorProvider(Provider):
    """Nothing leaves the server; the inbound media content is inline (base64) in media["data"]."""
    name = "simulator"

    def __init__(self):
        self.outbox: list[dict] = []

    def send_text(self, to, text):
        self.outbox.append({"to": to, "text": text})
        return Sent(f"sim-out-{len(self.outbox)}")

    def send_image(self, to, data, mime, filename, caption=""):
        self.outbox.append({"to": to, "image": filename, "caption": caption})
        return Sent(f"sim-out-{len(self.outbox)}")

    def send_buttons(self, to, text, buttons):
        self.outbox.append({"to": to, "text": text, "buttons": list(buttons)})
        return Sent(f"sim-out-{len(self.outbox)}")

    def send_document(self, to, data, mime, filename, caption=""):
        self.outbox.append({"to": to, "document": filename, "caption": caption})
        return Sent(f"sim-out-{len(self.outbox)}")

    def send_template(self, to, name, language, params):
        self.outbox.append({"to": to, "template": name, "language": language, "params": list(params)})
        return Sent(f"sim-out-{len(self.outbox)}")

    def download(self, media):
        return base64.b64decode(media.get("data") or ""), media.get("mime") or "application/octet-stream"

    def check(self):
        return {"ok": True, "message": "סימולטור — הודעות לא נשלחות לוואטסאפ", "details": []}


class MetaProvider(Provider):
    name = "meta"

    def __init__(self, phone_number_id: str, token: str, version: str = "v21.0", app_secret: str = "", waba_id: str = ""):
        if not phone_number_id or not token:
            raise ProviderError("חסרים Phone number ID או Access token של Meta")
        self.phone_number_id = phone_number_id.strip()
        self.base = f"https://graph.facebook.com/{(version or 'v21.0').strip()}"
        self.app_secret = app_secret or ""
        self.waba_id = (waba_id or "").strip()
        self.http = httpx.Client(timeout=TIMEOUT, headers={"Authorization": f"Bearer {token.strip()}"})

    def _post(self, path: str, **kw) -> dict:
        try:
            r = self.http.post(f"{self.base}/{path}", **kw)
        except httpx.TransportError as e:
            raise ProviderError(f"Meta לא זמין: {type(e).__name__}", transient=True)
        if r.status_code >= 400:
            raise ProviderError(_err(r), transient=r.status_code >= 500 or r.status_code == 429)
        return r.json()

    def send_text(self, to, text):
        data = self._post(f"{self.phone_number_id}/messages", json={
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "text",
            "text": {"body": text[:4096], "preview_url": True}})
        return Sent((data.get("messages") or [{}])[0].get("id"))

    def send_buttons(self, to, text, buttons):
        """Up to 3 choices: reply buttons (title ≤ 20); up to 10: a list (title ≤ 24). The body ≤ 1024 —
        a longer text goes first as its own message."""
        if not buttons or len(buttons) > 10:
            raise ProviderError("מספר כפתורים לא נתמך")
        if len(text) > 1024:
            self.send_text(to, text)
            text = "בחרו:"
        if len(buttons) <= 3:
            action = {"buttons": [{"type": "reply", "reply": {"id": bid[:256], "title": title[:20]}} for bid, title in buttons]}
            inter = {"type": "button", "body": {"text": text}, "action": action}
        else:
            rows = [{"id": bid[:200], "title": title[:24]} for bid, title in buttons]
            inter = {"type": "list", "body": {"text": text}, "action": {"button": "בחירה", "sections": [{"title": "אפשרויות", "rows": rows}]}}
        data = self._post(f"{self.phone_number_id}/messages", json={"messaging_product": "whatsapp", "recipient_type": "individual",
                                                                    "to": digits(to), "type": "interactive", "interactive": inter})
        return Sent((data.get("messages") or [{}])[0].get("id"))

    def _send_media(self, kind, to, data, mime, filename, caption=""):
        up = self._post(f"{self.phone_number_id}/media", data={"messaging_product": "whatsapp", "type": mime},
                        files={"file": (filename, data, mime)})
        body = {"messaging_product": "whatsapp", "to": digits(to), "type": kind, kind: {"id": up.get("id")}}
        if caption:
            body[kind]["caption"] = caption[:1024]
        if kind == "document":
            body[kind]["filename"] = filename[:240]
        res = self._post(f"{self.phone_number_id}/messages", json=body)
        return Sent((res.get("messages") or [{}])[0].get("id"))

    def send_image(self, to, data, mime, filename, caption=""):
        return self._send_media("image", to, data, mime, filename, caption)

    def send_document(self, to, data, mime, filename, caption=""):
        return self._send_media("document", to, data, mime, filename, caption)

    def send_template(self, to, name, language, params):
        """An approved template; `params` fill {{1}}, {{2}}… of its body. Its quick-reply buttons come back as type
        "button" with their text (parse) — create them with the bot's «כן» / «לא» words."""
        tpl = {"name": name, "language": {"code": language or "he"}}
        if params:
            tpl["components"] = [{"type": "body", "parameters": [{"type": "text", "text": (p or "—")[:1000]} for p in params]}]
        data = self._post(f"{self.phone_number_id}/messages", json={"messaging_product": "whatsapp", "to": digits(to),
                                                                    "type": "template", "template": tpl})
        return Sent((data.get("messages") or [{}])[0].get("id"))

    def download(self, media):
        try:
            meta = self.http.get(f"{self.base}/{media['id']}")
            if meta.status_code >= 400:
                raise ProviderError(_err(meta), transient=meta.status_code >= 500)
            info = meta.json()
            r = self.http.get(info["url"])
            if r.status_code >= 400:
                raise ProviderError(_err(r), transient=r.status_code >= 500)
        except httpx.TransportError as e:
            raise ProviderError(f"הורדת הקובץ נכשלה: {type(e).__name__}", transient=True)
        return r.content, info.get("mime_type") or media.get("mime") or "application/octet-stream"

    def account_info(self) -> dict:
        """The phone number's limits as Meta reports them (read only): the messaging limit tier, quality, throughput,
        name status — services/whatsapp/bot_stats.py. Fields a version does not know are simply missing."""
        fields = "display_phone_number,verified_name,quality_rating,messaging_limit_tier,throughput,name_status,platform_type,status"
        try:
            r = self.http.get(f"{self.base}/{self.phone_number_id}", params={"fields": fields})
            if r.status_code == 400:                  # an older API version: without the newer fields
                r = self.http.get(f"{self.base}/{self.phone_number_id}", params={"fields": "display_phone_number,verified_name,quality_rating,messaging_limit_tier"})
        except httpx.TransportError as e:
            raise ProviderError(f"Meta לא זמין: {type(e).__name__}", transient=True)
        if r.status_code >= 400:
            raise ProviderError(_err(r))
        return r.json()

    def check(self):
        try:
            r = self.http.get(f"{self.base}/{self.phone_number_id}",
                              params={"fields": "display_phone_number,verified_name,quality_rating,code_verification_status"})
        except httpx.TransportError as e:
            return {"ok": False, "message": f"אין חיבור ל-graph.facebook.com: {type(e).__name__}", "details": []}
        if r.status_code >= 400:
            hint = " — ה-Access token לא תקין או פג תוקף" if r.status_code in (400, 401, 403) else ""
            return {"ok": False, "message": _err(r) + hint, "details": []}
        d = r.json()
        details = [f"איכות: {d.get('quality_rating', '—')}", f"אימות: {d.get('code_verification_status', '—')}"]
        ok = True
        sub = self.subscription()
        if sub["checked"]:
            if sub["subscribed"]:
                details.append(f"האפליקציה {sub['app_name'] or sub['app_id']} רשומה לאירועי החשבון — הודעות נכנסות יגיעו ל-webhook")
            else:
                ok = False
                details.append("האפליקציה לא רשומה לאירועי חשבון ה-WhatsApp Business — Meta לא תשלח הודעות נכנסות. "
                               "לחצו «רישום האפליקציה לאירועים»")
        else:
            details.append(sub["note"])
        return {"ok": ok, "message": f"מחובר: {d.get('verified_name', '')} {d.get('display_phone_number', '')}".strip()
                + ("" if ok else " — אבל הודעות נכנסות לא יגיעו"), "details": details, "display_phone": d.get("display_phone_number")}

    def app_id(self) -> str:
        r = self.http.get(f"{self.base}/debug_token", params={"input_token": self.http.headers["Authorization"][7:]})
        return str(((r.json() or {}).get("data") or {}).get("app_id") or "") if r.status_code < 400 else ""

    def subscription(self) -> dict:
        """Is this token's app subscribed to the WABA's webhooks (POST /{waba}/subscribed_apps)? Without it no messages arrive."""
        if not self.waba_id:
            return {"checked": False, "note": "הזינו WhatsApp Business Account ID כדי לבדוק שהאפליקציה רשומה לאירועים"}
        try:
            app = self.app_id()
            r = self.http.get(f"{self.base}/{self.waba_id}/subscribed_apps")
        except httpx.TransportError as e:
            return {"checked": False, "note": f"בדיקת הרישום נכשלה: {type(e).__name__}"}
        if r.status_code >= 400:
            return {"checked": False, "note": f"בדיקת הרישום נכשלה: {_err(r)}"}
        apps = [(a.get("whatsapp_business_api_data") or {}) for a in (r.json() or {}).get("data") or []]
        mine = next((a for a in apps if str(a.get("id")) == app), None)
        return {"checked": True, "subscribed": mine is not None, "app_id": app, "app_name": (mine or {}).get("name"),
                "apps": [a.get("name") for a in apps]}

    def subscribe(self) -> dict:
        if not self.waba_id:
            raise ProviderError("חסר WhatsApp Business Account ID")
        self._post(f"{self.waba_id}/subscribed_apps")
        return self.subscription()

    def close(self):
        self.http.close()

    # --- webhook ---
    @staticmethod
    def signature_ok(app_secret: str, raw: bytes, header: Optional[str]) -> bool:
        if not app_secret:
            return False      # fail closed: Meta always signs; without the App secret the URL token alone would be the only check (audit 2026-11-06, M5)
        if not header or not header.startswith("sha256="):
            return False
        expected = hmac.new(app_secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, header[7:])

    @staticmethod
    def split_by_number(payload: dict) -> dict:
        """{phone_number_id or "": payload with only that number's changes} — one Meta app may serve the ticket bot's
        number and the «בוט טכנאים» number with one webhook (docs/WA_RELAY.md)."""
        out: dict = {}
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                pnid = str(((change.get("value") or {}).get("metadata") or {}).get("phone_number_id") or "")
                part = out.setdefault(pnid, {"object": payload.get("object"), "entry": []})
                part["entry"].append({**{k: v for k, v in entry.items() if k != "changes"}, "changes": [change]})
        return out

    @staticmethod
    def parse(payload: dict) -> tuple[list[Incoming], list[Delivery]]:
        msgs, statuses = [], []
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts") or []}
                for m in value.get("messages") or []:
                    t = m.get("type") or "other"
                    inc = Incoming(message_id=m.get("id") or "", phone=digits(m.get("from")), kind=t,
                                   profile_name=names.get(m.get("from")), raw=m)
                    if t == "text":
                        inc.text = (m.get("text") or {}).get("body")
                    elif t in ("image", "document", "video", "audio", "sticker"):
                        md = m.get(t) or {}
                        inc.media = {"id": md.get("id"), "mime": md.get("mime_type"), "filename": md.get("filename")}
                        inc.text = md.get("caption")
                    elif t == "button":
                        inc.kind, inc.text = "text", (m.get("button") or {}).get("text")
                    elif t == "interactive":
                        it = m.get("interactive") or {}
                        reply = it.get("button_reply") or it.get("list_reply") or {}
                        # our buttons carry the answer itself as the id (a command word / a menu number) — see send_buttons
                        inc.kind, inc.text = "text", reply.get("id") or reply.get("title")
                    elif t != "location":
                        inc.kind = "other"
                    if inc.message_id and inc.phone:
                        msgs.append(inc)
                for s in value.get("statuses") or []:
                    err = None
                    if s.get("errors"):
                        e = s["errors"][0]
                        err = f"{e.get('code', '')} {e.get('title', '')} {(e.get('error_data') or {}).get('details', '')}".strip()
                    statuses.append(Delivery(message_id=s.get("id") or "", status=s.get("status") or "", error=err))
        return msgs, statuses


class GreenProvider(Provider):
    name = "green"
    supports_polling = True

    def __init__(self, api_url: str, id_instance: str, token: str):
        if not api_url or not id_instance or not token:
            raise ProviderError("חסרים apiUrl, idInstance או apiTokenInstance של Green-API")
        self.base = f"{api_url.rstrip('/')}/waInstance{id_instance.strip()}"
        self.token = token.strip()
        self.http = httpx.Client(timeout=TIMEOUT)

    def _url(self, method: str, suffix: str = "") -> str:
        return f"{self.base}/{method}/{self.token}{suffix}"

    def _call(self, verb: str, method: str, suffix: str = "", **kw):
        try:
            r = self.http.request(verb, self._url(method, suffix), **kw)
        except httpx.TransportError as e:
            raise ProviderError(f"Green-API לא זמין: {type(e).__name__}", transient=True)
        if r.status_code >= 400:
            raise ProviderError(_err(r), transient=r.status_code >= 500 or r.status_code == 429)
        return r.json() if r.content else None

    @staticmethod
    def chat_id(phone: str) -> str:
        return f"{digits(phone)}@c.us"

    def send_text(self, to, text):
        d = self._call("POST", "sendMessage", json={"chatId": self.chat_id(to), "message": text[:20000]})
        return Sent((d or {}).get("idMessage"))

    def send_buttons(self, to, text, buttons):
        """Green-API reply buttons (up to 3; a beta of Green-API — when the account does not support them the call fails
        and the engine sends the text instead)."""
        if not buttons or len(buttons) > 3:
            raise ProviderError("Green-API: עד 3 כפתורים")
        d = self._call("POST", "sendInteractiveButtonsReply", json={
            "chatId": self.chat_id(to), "body": text[:4096],
            "buttons": [{"buttonId": bid[:100], "buttonText": title[:25]} for bid, title in buttons]})
        return Sent((d or {}).get("idMessage"))

    def send_image(self, to, data, mime, filename, caption=""):
        d = self._call("POST", "sendFileByUpload", data={"chatId": self.chat_id(to), "caption": caption, "fileName": filename},
                       files={"file": (filename, data, mime)})
        return Sent((d or {}).get("idMessage"))

    def download(self, media):
        url = media.get("url")
        if not url:
            raise ProviderError("אין קישור להורדת הקובץ")
        try:
            r = self.http.get(url)
        except httpx.TransportError as e:
            raise ProviderError(f"הורדת הקובץ נכשלה: {type(e).__name__}", transient=True)
        if r.status_code >= 400:
            raise ProviderError(_err(r), transient=r.status_code >= 500)
        return r.content, media.get("mime") or r.headers.get("content-type", "application/octet-stream").split(";")[0]

    def check(self):
        try:
            st = self._call("GET", "getStateInstance")
            info = self._call("GET", "getSettings") or {}
        except ProviderError as e:
            return {"ok": False, "message": str(e), "details": []}
        state = (st or {}).get("stateInstance")
        wid = (info.get("wid") or "").split("@")[0]
        ok = state == "authorized"
        return {"ok": ok, "message": "מחובר ומאושר" if ok else f"מצב המכשיר: {state} — יש לסרוק QR בחשבון Green-API",
                "details": [f"מספר: {wid}" if wid else "", f"incomingWebhook: {info.get('incomingWebhook', '—')}"],
                "display_phone": wid or None}

    def poll(self, limit: int = 20) -> list:
        """[(receipt_id, payload)] — the caller deletes each receipt after storing it (`ack`)."""
        out = []
        for _ in range(limit):
            d = self._call("GET", "receiveNotification", params={"receiveTimeout": 1})
            if not d:
                break
            out.append((d.get("receiptId"), d.get("body") or {}))
        return out

    def ack(self, receipt_id) -> None:
        self._call("DELETE", "deleteNotification", f"/{receipt_id}")

    def close(self):
        self.http.close()

    @staticmethod
    def parse(body: dict) -> tuple[list[Incoming], list[Delivery]]:
        t = body.get("typeWebhook")
        if t == "outgoingMessageStatus":
            st = {"sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed", "noAccount": "failed",
                  "notInGroup": "failed"}.get(body.get("status"), body.get("status") or "")
            return [], [Delivery(message_id=body.get("idMessage") or "", status=st, error=body.get("description"))]
        if t != "incomingMessageReceived":
            return [], []
        sender = body.get("senderData") or {}
        chat = sender.get("chatId") or ""
        if not chat.endswith("@c.us"):          # groups / channels are ignored
            return [], []
        md = body.get("messageData") or {}
        tm = md.get("typeMessage") or ""
        inc = Incoming(message_id=body.get("idMessage") or "", phone=digits(chat.split("@")[0]), kind="other",
                       profile_name=sender.get("senderName") or sender.get("chatName"), raw=body)
        if tm == "textMessage":
            inc.kind, inc.text = "text", (md.get("textMessageData") or {}).get("textMessage")
        elif tm in ("extendedTextMessage", "quotedMessage"):
            inc.kind, inc.text = "text", (md.get("extendedTextMessageData") or {}).get("text")
        elif tm in ("imageMessage", "documentMessage", "videoMessage", "audioMessage"):
            f = md.get("fileMessageData") or {}
            inc.kind = tm.replace("Message", "")
            inc.text = f.get("caption")
            inc.media = {"url": f.get("downloadUrl"), "mime": f.get("mimeType"), "filename": f.get("fileName")}
        elif tm == "stickerMessage":
            inc.kind = "sticker"
        elif tm == "locationMessage":
            inc.kind = "location"
        elif tm in ("buttonsResponseMessage", "listResponseMessage", "templateButtonsReplyMessage", "interactiveButtonsResponse",
                    "interactiveButtonsReply", "interactiveButtonReply"):
            inc.kind = "text"
            d = (md.get(tm) or md.get(tm + "Data") or md.get("buttonsResponseMessage") or md.get("listResponseMessage")
                 or md.get("templateButtonReplyMessage") or md.get("interactiveButtonsResponse") or {})
            # the id first: our buttons carry the answer itself (a command word / a menu number)
            inc.text = (d.get("selectedButtonId") or d.get("selectedId") or d.get("rowId") or d.get("buttonId")
                        or d.get("selectedButtonText") or d.get("title") or d.get("selectedDisplayText"))
        return ([inc] if inc.message_id and inc.phone else []), []


def guess_name(media: dict, kind: str, mime: str) -> str:
    name = (media or {}).get("filename")
    if name:
        return name[:200]
    ext = mimetypes.guess_extension(mime or "") or ""
    if ext == ".jpe":
        ext = ".jpg"
    return f"{kind}{ext}"


class UnconfiguredProvider(Provider):
    """The real provider could not be built (missing keys): every send fails with the reason, in the log."""
    name = "unconfigured"

    def __init__(self, reason: str):
        self.reason = reason

    def send_text(self, to, text):
        raise ProviderError(self.reason)

    def send_image(self, to, data, mime, filename, caption=""):
        raise ProviderError(self.reason)

    def send_buttons(self, to, text, buttons):
        raise ProviderError(self.reason)

    def send_document(self, to, data, mime, filename, caption=""):
        raise ProviderError(self.reason)

    def send_template(self, to, name, language, params):
        raise ProviderError(self.reason)

    def download(self, media):
        raise ProviderError(self.reason)

    def check(self):
        return {"ok": False, "message": self.reason, "details": []}


def build_provider(snapshot: dict) -> Provider:
    p = snapshot.get("provider")
    if p == "meta":
        return MetaProvider(snapshot.get("meta_phone_number_id") or "", snapshot.get("meta_access_token") or "",
                            snapshot.get("meta_api_version") or "v21.0", snapshot.get("meta_app_secret") or "",
                            snapshot.get("meta_waba_id") or "")
    if p == "green":
        return GreenProvider(snapshot.get("green_api_url") or "", snapshot.get("green_id_instance") or "",
                             snapshot.get("green_api_token") or "")
    return SimulatorProvider()
