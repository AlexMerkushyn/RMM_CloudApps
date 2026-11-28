/** Mail to employees (backend routers/employee_mail.py, docs/EMPLOYEE_MAIL.md) */
export interface MailField { token: string; label: string; sensitive: boolean }
/** A file of a mail: a document of the library (`doc`) or a file taken from the computer (`file`) */
export interface MailAttachmentRef { type: 'doc' | 'file'; id: string; name: string; size?: number | null; sent_as?: 'original' | 'pdf' }
export interface EmployeeMailTemplate { id: string; name: string; subject: string; body: string; attachments: MailAttachmentRef[]; created_by: string | null; updated_by: string | null; updated_at: string | null }
export interface MailRecipientPlan { id: string; name: string; email: string; ok: boolean; reason: string | null; subject?: string; html?: string; missing?: string[] }
export interface MailPreview { recipients: MailRecipientPlan[]; uses_password: boolean; can_send: number }
export interface MailSendResult { sent: number; failed: number; skipped: number; results: { id: string; name: string; email: string; ok: boolean; skipped: boolean; reason: string | null }[] }
export interface MailBody { employee_ids: string[]; subject: string; body: string; attachments: { type: string; id: string }[]; template_id?: string | null; signature?: boolean }
