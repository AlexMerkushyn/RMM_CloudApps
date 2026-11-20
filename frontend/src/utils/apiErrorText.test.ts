import { describe, expect, it } from 'vitest';
import { apiErrorText, SERVER_ERROR_TEXT, SERVER_UNREACHABLE_TEXT } from './passwords';

const axiosErr = (status?: number, data?: unknown) =>
    Object.assign(new Error('Request failed'), { isAxiosError: true, response: status ? { status, data } : undefined });

describe('apiErrorText', () => {
    it('uses the server detail first', () => {
        expect(apiErrorText(axiosErr(503, { detail: 'השרת אינו זמין' }), 'x')).toBe('השרת אינו זמין');
    });
    it('says server error for a 5xx without detail, never the action text (incident 2026-11-20)', () => {
        expect(apiErrorText(axiosErr(500, '<html>'), 'שם משתמש או סיסמה שגויים')).toBe(SERVER_ERROR_TEXT);
        expect(apiErrorText(axiosErr(502), 'שם משתמש או סיסמה שגויים')).toBe(SERVER_ERROR_TEXT);   // nginx: the API is down
        expect(apiErrorText(axiosErr(504, ''), 'x')).toBe(SERVER_ERROR_TEXT);
    });
    it('says the server is unreachable when there is no answer at all', () => {
        expect(apiErrorText(axiosErr(), 'x')).toBe(SERVER_UNREACHABLE_TEXT);
    });
    it('keeps the fallback for a 4xx without detail', () => {
        expect(apiErrorText(axiosErr(401, {}), 'שם משתמש או סיסמה שגויים')).toBe('שם משתמש או סיסמה שגויים');
    });
});
