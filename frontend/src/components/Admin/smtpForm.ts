/** Helpers of SmtpServerForm («דואר יוצא»). */
import type { SmtpSecurity, SmtpServer, SmtpServerIn } from '../../api/client';

export const SECURITY_LABELS: Record<SmtpSecurity, string> = {
    starttls: 'STARTTLS (בדרך כלל פורט 587)',
    ssl: 'SSL/TLS מלא (בדרך כלל פורט 465)',
    none: 'ללא הצפנה (relay פנימי, פורט 25)',
};
export const DEFAULT_PORT: Record<SmtpSecurity, number> = { starttls: 587, ssl: 465, none: 25 };

export const emptyServer = (): SmtpServerIn => ({
    host: '', port: 587, security: 'starttls', username: '', password: '', clear_password: false,
    verify_certs: true, sender_email: '', sender_name: '', recipients: '',
});

export const serverFrom = (s: SmtpServer): SmtpServerIn => ({
    host: s.host || '', port: s.port || 587, security: s.security || 'starttls', username: s.username || '', password: '',
    clear_password: false, verify_certs: s.verify_certs !== false, sender_email: s.sender_email || '',
    sender_name: s.sender_name || '', recipients: s.recipients || '',
});

export const serverValid = (s: SmtpServerIn) => !!s.host.trim() && s.port > 0 && s.port < 65536 && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(s.sender_email.trim());
