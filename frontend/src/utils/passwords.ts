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
    return fallback;
};
