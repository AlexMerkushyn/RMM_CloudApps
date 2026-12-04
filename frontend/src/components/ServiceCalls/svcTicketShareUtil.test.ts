import { describe, expect, it } from 'vitest';
import { buildIcs, icsEscape, icsFold, outlookWebLink, reminderStart, ticketLink, ticketSummary } from './svcTicketShareUtil';

const ev = {
    start: new Date('2026-12-05T07:00:00Z'), minutes: 30, alarm: 15, title: 'SC26001234 — מדפסת, לא מדפיסה; דחוף',
    docno: 'SC26001234', text: 'לקוח: בדיקה\nטלפון: 050-1234567', url: 'https://portal.example/service-calls/ticket/SC26001234',
};

describe('svcTicketShareUtil', () => {
    it('links the full page of the ticket', () => {
        expect(ticketLink('SC26001234', 'https://p.example')).toBe('https://p.example/service-calls/ticket/SC26001234');
    });

    it('summary: the filled fields and the text, cut when long', () => {
        const s = ticketSummary({ details: 'מדפסת', company: 'לקוח בדיקה', cust_des: null, custname: '1', contact_name: 'יעל', contact_mobile: null,
            contact_phone: '03-1234567', state_label: 'בטיפול', owner: 'דודי', started_at: null, full_text: 'א'.repeat(3100) });
        expect(s).toContain('לקוח: לקוח בדיקה');
        expect(s).toContain('טלפון: 03-1234567');
        expect(s).toContain('מצב: בטיפול · אצל דודי');
        expect(s).not.toContain('נפתחה');
        expect(s.endsWith('…')).toBe(true);
    });

    it('the default moment: the next full hour, else 09:00', () => {
        expect(reminderStart(new Date(2026, 11, 4, 10, 20)).getHours()).toBe(11);
        const late = reminderStart(new Date(2026, 11, 4, 17, 30));
        expect([late.getDate(), late.getHours()]).toEqual([5, 9]);
        const early = reminderStart(new Date(2026, 11, 4, 5, 10));
        expect([early.getDate(), early.getHours(), early.getMinutes()]).toEqual([4, 9, 0]);
    });

    it('ics: escaped text, folded lines of ≤ 75 bytes, CRLF, an alarm', () => {
        const ics = buildIcs(ev, new Date('2026-12-04T10:00:00Z'));
        expect(ics).toContain('DTSTART:20261205T070000Z\r\n');
        expect(ics).toContain('DTEND:20261205T073000Z\r\n');
        expect(ics).toContain('TRIGGER:-PT15M');
        expect(ics.endsWith('END:VCALENDAR\r\n')).toBe(true);
        const enc = new TextEncoder();
        for (const line of ics.split('\r\n')) expect(enc.encode(line).length).toBeLessThanOrEqual(75);
        const unfolded = ics.replace(/\r\n /g, '');
        expect(unfolded).toContain('SUMMARY:SC26001234 — מדפסת\\, לא מדפיסה\\; דחוף');
        expect(unfolded).toContain('050-1234567');
    });

    it('fold never splits a character', () => {
        const folded = icsFold(`DESCRIPTION:${'שלום '.repeat(40)}`);
        expect(folded.replace(/\r\n /g, '')).toBe(`DESCRIPTION:${'שלום '.repeat(40)}`);
        expect(icsEscape('a\\b\nc')).toBe('a\\\\b\\nc');
    });

    it('Outlook on the web: the compose form with the times and the link in the body', () => {
        const u = new URL(outlookWebLink(ev));
        expect(u.hostname).toBe('outlook.office.com');
        expect(u.searchParams.get('startdt')).toBe('2026-12-05T07:00:00.000Z');
        expect(u.searchParams.get('enddt')).toBe('2026-12-05T07:30:00.000Z');
        expect(u.searchParams.get('body')?.startsWith(ev.url)).toBe(true);
    });
});
