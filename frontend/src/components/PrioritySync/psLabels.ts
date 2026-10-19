/** Labels of sync actions / run statuses (RunRows, PrioritySyncSection, EmployeesSyncBar). */
export const ACTION: Record<string, { label: string; color: 'default' | 'primary' | 'secondary' | 'success' | 'warning' | 'error' | 'info' }> = {
    update: { label: 'עדכון', color: 'primary' }, create_priority: { label: 'איש קשר חדש ב-Priority', color: 'secondary' },
    create_portal: { label: 'עובד חדש בפורטל', color: 'info' }, linked: { label: 'קושר', color: 'success' }, unchanged: { label: 'ללא שינוי', color: 'default' },
    missing: { label: 'נמחק ב-Priority', color: 'warning' }, error: { label: 'שגיאה', color: 'error' }, none: { label: '—', color: 'default' },
    skipped: { label: 'לא נשלח', color: 'warning' }, awaiting: { label: 'ממתין לשליחה', color: 'warning' }, suggested: { label: 'הצעת קישור', color: 'warning' }, fields: { label: 'שדות חדשים', color: 'info' },
};
export const STATUS: Record<string, { label: string; color: 'default' | 'success' | 'warning' | 'error' | 'info' }> = {
    ok: { label: 'תקין', color: 'success' }, partial: { label: 'חלקי', color: 'warning' }, error: { label: 'שגיאה', color: 'error' }, running: { label: 'רץ', color: 'info' },
};
