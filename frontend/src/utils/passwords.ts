/** Mirrors backend app/core/passwords.py (the backend is authoritative and returns a Hebrew reason) */
export const PASSWORD_MIN_LENGTH = 10;
export const PASSWORD_HINT = `לפחות ${PASSWORD_MIN_LENGTH} תווים, ללא שם המשתמש ולא סיסמה נפוצה`;

/** Human-readable message from an API error (FastAPI `detail` string or validation list) */
export const apiErrorText = (err: unknown, fallback: string) => {
    const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg).replace(/^Value error, /, '');
    // an Error thrown by our own code (not an HTTP failure) carries a user-facing message
    if (err instanceof Error && !(err as { isAxiosError?: boolean }).isAxiosError && err.message) return err.message;
    // The server failed or did not answer (nginx 502/504, no network): say so — the action's own text («שם משתמש או סיסמה
    // שגויים» at login) would mislead; incident 2026-11-20, docs/ops/PROD_UPDATES_AND_TIMESCALEDB.md
    const ax = err as { isAxiosError?: boolean; response?: { status?: number } };
    if (ax?.isAxiosError && !ax.response) return SERVER_UNREACHABLE_TEXT;
    if ((ax?.response?.status ?? 0) >= 500) return SERVER_ERROR_TEXT;
    return fallback;
};

export const SERVER_UNREACHABLE_TEXT = 'אין תקשורת עם שרת הפורטל. בדקו את החיבור ונסו שוב בעוד כמה דקות';
export const SERVER_ERROR_TEXT = 'שגיאת שרת. נסו שוב, ואם זה חוזר — פנו למנהל המערכת';
