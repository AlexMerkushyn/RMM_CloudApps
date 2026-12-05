/** helpers of `SvcTicketShare.tsx` (owner 2026-12-04): the ticket's link, its text for a calendar event, Outlook on the web's «new
 *  event» link and an .ics file (RFC 5545 — escaped text, lines folded at 75 bytes, CRLF, an alarm). Unit tests: svcTicketShareUtil.test.ts */
import type { SvcTicketCard } from '../../types/serviceCalls';

/** the ticket's full page on the address this portal is open on */
export const ticketLink = (docno: string, origin: string = window.location.origin) => `${origin}/service-calls/ticket/${encodeURIComponent(docno)}`;

const TEXT_MAX = 3000;

type Summ = Pick<SvcTicketCard, 'details' | 'company' | 'cust_des' | 'custname' | 'contact_name' | 'contact_mobile' | 'contact_phone' | 'state_label'
    | 'owner' | 'started_at' | 'full_text'>;

/** the event's description: who, what, and the ticket's text (cut at TEXT_MAX) */
export const ticketSummary = (t: Summ): string => {
    const opened = t.started_at ? new Date(t.started_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '';
    const lines = [
        ['לקוח', t.company || t.cust_des || t.custname],
        ['איש קשר', t.contact_name],
        ['טלפון', t.contact_mobile || t.contact_phone],
        ['נושא', t.details],
        ['מצב', [t.state_label, t.owner ? `אצל ${t.owner}` : ''].filter(Boolean).join(' · ')],
        ['נפתחה', opened],
    ].filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`);
    let text = (t.full_text || '').trim();
    if (text.length > TEXT_MAX) text = `${text.slice(0, TEXT_MAX)}…`;
    return text ? `${lines.join('\n')}\n\nתוכן הקריאה:\n${text}` : lines.join('\n');
};

/** the default moment: the next full hour within 08:00–18:00, otherwise 09:00 of the next working morning */
export const reminderStart = (now: Date): Date => {
    const d = new Date(now);
    d.setMinutes(0, 0, 0);
    d.setHours(d.getHours() + 1);
    if (d.getHours() < 8) { d.setHours(9); return d; }
    if (d.getHours() >= 18) { d.setDate(d.getDate() + 1); d.setHours(9); }
    return d;
};

export interface CalEvent { start: Date; minutes: number; alarm: number; title: string; docno: string; text: string; url: string }

const WEB_BODY_MAX = 1200;      // the link is a URL — Hebrew grows ×6 when encoded

/** Outlook on the web: the «new event» form filled in — the person saves it there */
export const outlookWebLink = (e: CalEvent): string => {
    const end = new Date(e.start.getTime() + e.minutes * 60000);
    let body = `${e.url}\n\n${e.text}`;
    if (body.length > WEB_BODY_MAX) body = `${body.slice(0, WEB_BODY_MAX)}…`;
    const q = new URLSearchParams({ path: '/calendar/action/compose', rru: 'addevent', subject: e.title, body, startdt: e.start.toISOString(), enddt: end.toISOString() });
    return `https://outlook.office.com/calendar/0/deeplink/compose?${q.toString()}`;
};

const utc = (d: Date) => d.toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
export const icsEscape = (s: string) => s.replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\r?\n/g, '\\n');

/** RFC 5545 §3.1: a content line longer than 75 octets continues on the next line after one space (never splitting a character) */
export const icsFold = (line: string): string => {
    const enc = new TextEncoder();
    const out: string[] = [];
    let cur = '';
    let bytes = 0;
    for (const ch of line) {
        const n = enc.encode(ch).length;
        const limit = out.length ? 74 : 75;          // a continuation line starts with the space
        if (bytes + n > limit) { out.push(cur); cur = ''; bytes = 0; }
        cur += ch;
        bytes += n;
    }
    out.push(cur);
    return out.join('\r\n ');
};

export const buildIcs = (e: CalEvent, now: Date = new Date()): string => {
    const end = new Date(e.start.getTime() + e.minutes * 60000);
    const lines = [
        'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//CloudApps//Service Calls//HE', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
        'BEGIN:VEVENT',
        `UID:${e.docno}-${e.start.getTime()}@service-calls`,
        `DTSTAMP:${utc(now)}`, `DTSTART:${utc(e.start)}`, `DTEND:${utc(end)}`,
        `SUMMARY:${icsEscape(e.title)}`,
        `DESCRIPTION:${icsEscape(`${e.url}\n\n${e.text}`)}`,
        `URL:${e.url}`,
        'BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${icsEscape(e.title)}`, `TRIGGER:-PT${Math.max(0, e.alarm)}M`, 'END:VALARM',
        'END:VEVENT', 'END:VCALENDAR',
    ];
    return `${lines.map(icsFold).join('\r\n')}\r\n`;
};
