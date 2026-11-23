/** Mirrors backend app/core/passwords.py (the backend is authoritative and returns a Hebrew reason) */
export const PASSWORD_MIN_LENGTH = 10;
export const PASSWORD_HINT = `לפחות ${PASSWORD_MIN_LENGTH} תווים, ללא שם המשתמש ולא סיסמה נפוצה`;

/** Human-readable message from an API error (FastAPI `detail` string or validation list) */
export const apiErrorText = (err: unknown, fallback: string) => {
    const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return validationText(detail[0]);
    // an Error thrown by our own code (not an HTTP failure) carries a user-facing message
    if (err instanceof Error && !(err as { isAxiosError?: boolean }).isAxiosError && err.message) return err.message;
    // The server failed or did not answer (nginx 502/504, no network): say so — the action's own text («שם משתמש או סיסמה
    // שגויים» at login) would mislead; incident 2026-11-20, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md
    const ax = err as { isAxiosError?: boolean; response?: { status?: number } };
    if (ax?.isAxiosError && !ax.response) return SERVER_UNREACHABLE_TEXT;
    if ((ax?.response?.status ?? 0) >= 500) return SERVER_ERROR_TEXT;
    return fallback;
};

/** a field the server's validation refused — in Hebrew (owner 2026-11-23: never «Field required»); our own checks («Value error, …») as they are */
const VALIDATION_HE: Record<string, string> = {
    missing: 'חסר שדה חובה', string_too_long: 'הטקסט ארוך מדי', string_too_short: 'הטקסט קצר מדי', int_parsing: 'צריך מספר שלם',
    int_type: 'צריך מספר שלם', float_parsing: 'צריך מספר', decimal_parsing: 'צריך מספר', date_from_datetime_parsing: 'תאריך לא תקין',
    date_parsing: 'תאריך לא תקין', datetime_parsing: 'תאריך ושעה לא תקינים', datetime_from_date_parsing: 'תאריך ושעה לא תקינים',
    greater_than_equal: 'הערך קטן מדי', less_than_equal: 'הערך גדול מדי', too_long: 'יותר מדי פריטים', too_short: 'חסרים פריטים',
    uuid_parsing: 'בחירה לא תקינה', enum: 'בחירה לא תקינה', literal_error: 'בחירה לא תקינה', string_pattern_mismatch: 'ערך לא תקין',
    bool_parsing: 'ערך לא תקין', string_type: 'צריך טקסט', email: 'כתובת מייל לא תקינה', value_error: 'ערך לא תקין',
};
const validationText = (e: { msg?: unknown; type?: unknown; loc?: unknown }) => {
    const msg = String(e.msg ?? '');
    if (msg.startsWith('Value error, ')) return msg.slice('Value error, '.length);
    if (/[\u0590-\u05FF]/.test(msg)) return msg;
    const he = VALIDATION_HE[String(e.type ?? '')] || 'אחד השדות לא תקין';
    const loc = Array.isArray(e.loc) ? e.loc.filter(x => x !== 'body' && typeof x === 'string') : [];
    return loc.length ? `${he} (${loc[loc.length - 1]})` : he;
};

export const SERVER_UNREACHABLE_TEXT = 'אין תקשורת עם שרת הפורטל. בדקו את החיבור ונסו שוב בעוד כמה דקות';
export const SERVER_ERROR_TEXT = 'שגיאת שרת. נסו שוב, ואם זה חוזר — פנו למנהל המערכת';
