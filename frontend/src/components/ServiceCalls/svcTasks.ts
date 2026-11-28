/**
 * «משימות» — the helpers of the task screens (owner 2026-11-28, 3rd round «проработай дизайн модуля задач»): the people of the portal
 * (loaded once per page load and shared by every picker), dates, the colour of a kind / a column, the reminder's quick times.
 */
import { api } from '../../api/client';
import type { SvcTaskStatus } from '../../types/serviceCalls';
import { localInput } from './svcTicketUtil';

export type TaskPerson = { id: string; name: string; access: boolean };

let peopleOnce: Promise<TaskPerson[]> | null = null;
/** every active user of the portal (a task may go to anyone) — one request per page load; a failure is asked again next time */
export const taskPeople = (): Promise<TaskPerson[]> => {
    if (!peopleOnce) peopleOnce = api.svcTaskPeople().catch(e => { peopleOnce = null; throw e; });
    return peopleOnce;
};

export const dt = (v?: string | null) => (v ? new Date(v).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' }) : '');

/** «היום 14:30» / «מחר 09:00» / «ה׳ 3.12 10:00» — short and readable on a row */
export const when = (v?: string | null) => {
    if (!v) return '';
    const d = new Date(v);
    const t = d.toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' });
    const day = (x: Date) => x.toLocaleDateString('en-CA');
    const now = new Date();
    if (day(d) === day(now)) return `היום ${t}`;
    if (day(d) === day(new Date(now.getTime() + 86400_000))) return `מחר ${t}`;
    if (day(d) === day(new Date(now.getTime() - 86400_000))) return `אתמול ${t}`;
    return `${d.toLocaleDateString('he-IL', { weekday: 'short', day: 'numeric', month: 'numeric' })} ${t}`;
};

export const HOW: Record<string, string> = { owner: 'מטפל הקריאה', manager: 'המנהל התורן' };

/** the board's columns — the same dots everywhere (list, board, window) */
export const STATUS_ORDER: SvcTaskStatus[] = ['new', 'doing', 'waiting'];
export const STATUS_DOT: Record<SvcTaskStatus, string> = { new: '#4FC3F7', doing: '#0277BD', waiting: '#90A4AE' };

/** what kind of task — a pill's tone (the portal made it by itself / a person) */
export type PillTone = 'grey' | 'amber' | 'green' | 'navy' | 'red' | 'blue';
const TONE: Record<string, PillTone> = {
    manual: 'grey', ticket: 'grey', call: 'blue', wait: 'grey', replied: 'red', sla: 'red', outbox: 'red', survey: 'red', due: 'amber',
    visit_late: 'amber', quote_late: 'amber', quote_noanswer: 'amber', lab_part: 'navy', lab_stuck: 'navy', mention: 'blue', transfer: 'blue',
    vip: 'amber', recurring: 'green', acronis_fail: 'red', acronis_stale: 'amber', fw_offline: 'red', fw_firmware: 'blue', fw_vuln: 'red',
    domain_expiry: 'amber', ssl_expiry: 'amber', m365_alert: 'red', missed: 'blue',
};
export const kindTone = (kind: string): PillTone => TONE[kind] || 'grey';
/** a person's task has no kind pill — only what the portal made by itself shows where it came from */
export const showKind = (kind?: string) => !!kind && !['manual', 'ticket'].includes(kind);

/** the reminder's quick times: in an hour, in 3 hours, today 16:00 (while ahead), tomorrow 09:00 / 14:00, Sunday 09:00 */
export const reminderPresets = (): { label: string; value: string }[] => {
    const now = new Date();
    const at = (days: number, h: number) => { const d = new Date(now); d.setDate(d.getDate() + days); d.setHours(h, 0, 0, 0); return d; };
    const out: { label: string; value: string }[] = [
        { label: 'בעוד שעה', value: localInput(new Date(now.getTime() + 3600_000)) },
        { label: 'בעוד 3 שעות', value: localInput(new Date(now.getTime() + 3 * 3600_000)) },
    ];
    if (at(0, 16) > new Date(now.getTime() + 15 * 60_000)) out.push({ label: 'היום 16:00', value: localInput(at(0, 16)) });
    out.push({ label: 'מחר 09:00', value: localInput(at(1, 9)) }, { label: 'מחר 14:00', value: localInput(at(1, 14)) });
    const toSunday = (7 - now.getDay()) % 7 || 7;
    if (toSunday > 1) out.push({ label: 'ראשון 09:00', value: localInput(at(toSunday, 9)) });
    return out;
};
