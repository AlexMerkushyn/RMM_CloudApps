/** «שליחת מייל ללקוח» in «המתנה» (owner 2026-12-01) — the window's state and checks; the box is `SvcWaitMail.WaitMailBox`. */
import type { SvcTicketCard } from '../../types/serviceCalls';

export type WaitMail = { on: boolean; to: string };
export const NO_MAIL: WaitMail = { on: false, to: '' };
export const EMAIL = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

/** the box belongs to this reason (and the option is on) */
export const waitMailFor = (t: SvcTicketCard, reason: string) => !!t.wait_mail?.enabled && t.wait_mail.reasons.includes(reason);
/** the default template's text, filled with the ticket's details by the server ('' when none is set or it is not active) */
export const waitMailTemplate = (t: SvcTicketCard) => t.templates.find(x => x.id === t.wait_mail?.template_id)?.text || '';
/** what the window starts with when this reason is chosen: ticked by the setting, the contact's e-mail */
export const waitMailStart = (t: SvcTicketCard, reason: string): WaitMail =>
    ({ on: waitMailFor(t, reason) && !!t.wait_mail?.checked && !t.wait_mail?.why, to: t.wait_mail?.to || '' });
/** why «שמירה» is not possible yet with the box ticked (null = it is) */
export const waitMailProblem = (m: WaitMail, text: string): string | null =>
    !m.on ? null : !m.to.trim() ? 'חסרה כתובת מייל' : !EMAIL.test(m.to.trim()) ? 'כתובת המייל לא תקינה' : !text.trim() ? 'כותבים ב«תיאור» את הטקסט שיישלח' : null;
