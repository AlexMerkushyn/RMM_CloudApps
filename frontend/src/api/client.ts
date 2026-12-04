import type { AdOptions, AdState, AdUserRow } from '../types/adSync';
import type { PsUsageDay, PsApplyResult, PsCustomer, PsMatch, EmployeeDeleteResult, PsCompany, PsCompanyState, PsDeletion, PsOptions, PsRun, PsSettings } from '../types/prioritySync';
import type { KmsArticle, KmsArticleIn, KmsArticleShort, KmsAssignable, KmsConfirmRequestRow, KmsConfirmation, KmsCounts, KmsMyStatus, KmsFolder, KmsPromotion, KmsVersion, KmsVersionItem, KmsZone } from '../types/kms';
import type { ApplyResult, AutofillResult, HomeData, HomePage, HomeTemplate } from '../types/portfolioHome';
import type {
    M365CompanyRow, M365Overview, M365Plan, M365PushRun, M365Report, M365ReportMeta, M365Request, M365SecurityRow, M365Settings, M365Sku,
    M365SyncRun, M365Tenant, M365UserRow, M365Insight, M365Event, M365Device, M365AlertsPage, M365AlertRule, M365AlertPreview,
} from '../types/m365';
import axios from 'axios';
import type {
    DiagramListItem, DiagramRecord, DiagramSaveResult, DiagramVersionItem, DiagramVersionRecord, DiagramLibrary,
    LinkedArticle, LinkedDiagram,
} from '../types/diagram';
import type {
    CloudflareZone, Domain, DomainChange, DomainsOverview, DomainCreateResult, DomainIntegration, DomainRecipient, DomainSettings,
    DomainSettingsUpdate, IntegrationsListing, NotificationLog, ScanDetail, ScanSummary, SkippedDomain,
} from '../types/domain';
import type { FeedbackCreate, FeedbackReport, FeedbackSettings } from '../types/feedback';
import type { DuoSettings, DuoSettingsUpdate, LoginResponse, MfaStatus } from '../types/mfa';
import type { LetsEncryptRequest, TlsCertificate, TlsEvent, TlsStatus } from '../types/tls';
import type { EmpSettings } from '../components/Employees/employeeFields';

export interface EmpImportColumn {
    index: number;
    header: string;
    samples: string[];
    filled: number;
    /** type suggested for a new field from the values */
    new_type: string;
    target: string;          // field key | 'terminated_date' | '__new__' | '__ignore__'
    reason: 'saved' | 'label' | 'alias' | 'content' | 'new' | 'empty';
}
export interface EmpImportPreview {
    filename: string;
    sheets: string[];
    sheet: string;
    header_row: number;
    rows: number;
    columns: EmpImportColumn[];
    settings: EmpSettings;
    /** owner 2026-11-26: can this person compare the new rows with Microsoft 365 (and why not), the fields M365 fills, the
     *  company's remembered template; can they tie ScreenConnect / Acronis computers */
    m365?: { available: boolean; reason: string | null; users: number; fields: string[]; template: Record<string, EmpSourceMode> };
    devices?: EmpDeviceRights;
}
/** where a field of a new row comes from (services/employee_import_m365.py) */
export type EmpSourceMode = 'file' | 'm365' | 'none' | 'file_m365' | 'm365_file';
export type EmpSourceSide = 'file' | 'm365' | 'none';
export interface EmpImportM365Field { key: string; label: string; file: string; m365: string; choice: EmpSourceSide; manual: boolean }
export interface EmpImportOptions {
    sheet?: string | null;
    header_row?: number | null;
    mapping: { index: number; target: string; label?: string; type?: string }[];
    /** an existing employee (owner 2026-10-20): a suggestion with the comparison / skip / add anyway */
    mode: 'add' | 'suggest' | 'skip';
    match_by: 'auto' | 'email' | 'phone' | 'username' | 'full_name';
    dry_run: boolean;
    remember?: boolean;
    /** what a person chose for a matched row in the check step: {row: {action, choices}} */
    decisions?: Record<string, EmpImportDecision>;
    /** Microsoft 365 (owner 2026-11-26): off unless ticked; the template for every row, a row's choices by hand
     *  ({row: {field: side, __link__: 'no'}}) */
    m365?: boolean;
    m365_template?: Record<string, EmpSourceMode>;
    m365_rows?: Record<string, Record<string, string>>;
    /** computers for the new rows and ScreenConnect → Acronis pairs (owner 2026-11-26) */
    devices?: Record<string, { session_id: string; mode: 'share' | 'move' }[]>;
    pairs?: Record<string, string | null>;
}
/** employees ↔ ScreenConnect computers ↔ Acronis machines (owner 2026-11-26, routers/employee_devices.py) */
export interface EmpDeviceRights { sc: boolean; acronis: boolean }
export interface EmpAcronisMachine { resource_id: string; name: string | null; status?: string | null; online?: boolean | null; os_name?: string | null;
    last_backup?: string | null; last_success?: string | null; gone?: boolean; sc_session_id?: string | null }
export interface EmpScMachine {
    session_id: string; name: string | null; machine_name: string | null; user_name: string | null; status: string; os_name: string | null;
    serial: string | null; model: string | null; is_server: boolean; last_connected_at: string | null; removed: boolean;
    employees: string[]; acronis?: EmpAcronisMachine | null; acronis_guess?: string | null;
}
export interface EmpDevices { rights: EmpDeviceRights; links: Record<string, string[]>; machines: EmpScMachine[]; acronis: EmpAcronisMachine[] }
export interface EmpImportDecision { action: 'merge' | 'separate' | 'skip'; choices?: Record<string, string> }
export interface EmpImportRow {
    row: number; name: string; action: 'create' | 'update' | 'skip' | 'error' | 'suggest' | 'merge' | 'same'; reason?: string; problems: string[];
    /** the comparison with the existing employee (dry run, a row that changes something) — the check step merges from it */
    compare?: EmpMergePreview;
    /** the existing employee found (owner 2026-10-19: by e-mail → phone → name) and what changes in it, field by field */
    match?: { id: string; name: string; by: string };
    changes?: { label: string; old: string; new: string; priority: boolean }[];
    /** a new row that looks like a Microsoft 365 user (only with m365) — the source of every field */
    m365?: { id: string; name: string | null; upn: string | null; by: string; rejected: boolean; fields: EmpImportM365Field[];
        /** the user waits on «אישור לעובדים»: the import approves that row (owner 2026-11-27) */
        waiting?: boolean };
    /** a new row's e-mail / user name — to suggest its computer */
    who?: { email: string; username: string };
}
export interface EmpImportResult {
    dry_run: boolean;
    counts: { create: number; update: number; skip: number; error: number; suggest?: number; merge?: number; same?: number; m365?: number };
    rows: EmpImportRow[];
    total_rows: number;
    new_fields: string[];
    added_options: Record<string, string[]>;
    warnings: number;
}
import type {
    M2pCheck, M2pCustomer, M2pEmail, M2pHealth, M2pImportStatus, M2pPreview, M2pSchedule, M2pSettings, M2pSettingsIn, M2pWorkerStatus,
} from '../types/mail2priority';
import type { AcrBillingStatus, AcrFinDetail, AcrFinOverview, AcrFinanceSettings, AcrPricePreview, AcrPriceTable, AcrInvoiceRow, AcrPlanRow, AcrTariff, AcrTariffSettings, AcrBillingImport, AcrAutoFetch, AcrRemoteReportRow, AcrInvoiceView, AcrSkuRow, AcrUsageAvailable, AcrUsageConfig, AcrUsageReport, AcrSchedule, AcrAlert, AcrCustomer, AcrCustomerRow, AcrDeviceFull, AcrDeviceShort, AcrArchive, AcrOverview, AcrRecoveryPoint, AcrReport, AcrReportConfig, AcrReportColumn, AcrSyncRun } from '../types/acronis';
import type { VaCallFull, VaCallRow, VaConfig, VaExtract, VaCosts, VaLocal, VaSpend, VaPrompt, VaSettings, VaSimReply, VaStatus, VaSttResult } from '../types/voiceAi';
import type { WaCheck, WaConversation, WaConversationDetail, WaEvent, WaSettings, WaSettingsIn, WaStatusOut } from '../types/whatsapp';
import type { DiagFull, DiagSummary } from '../types/diagnostics';
import type { DocFolderRow, DocFull, DocShort } from '../types/documents';
import type { EmployeeMailTemplate, MailBody, MailField, MailPreview, MailSendResult } from '../types/employeeMail';
import type { FwAdvisory, FwAlertsCfg, FwCli, FwCompany, FwConfigRow, FwDevice, FwDiagnosis, FwOverview, FwPush, FwSettings } from '../types/firewall';
import type { TpCall, TpMyDevices, TpNumberInfo, TpCallsData, TpCallsQuery, TpStats, TpCompanyReport, TpAdminPwd, TpBlf, TpBlfRow, TpAmi, TpAmiIn, TpLive, TpCert, TpMonitor, TpMonitorSettings, TpSecurity, TpSecuritySettings, TpLines, TpSecurityEvent, TpRestrictions, TpChangeOp, TpChangePreview, TpChangeApplied, TpProvision, TpExtension, TpPhone, TpPhoneIn, TpPhonesData, TpPutResult, TpTemplate, TpTemplatePreview, TpTemplateVersion, TpUnknownData, TpSearchRow, TpSettings, TpSettingsIn, TpStatus, TpUser } from '../types/telephony';
import type { ScCompany, ScGroup, ScMachine, ScMachineFull, ScOverview, ScSettings, ScSettingsIn, ScSyncStatus } from '../types/screenconnect';
import type { SvcAssigned, SvcAssistResult, SvcPrioFile, SvcNoticePreview, SvcIncident, SvcIncidentPlan, SvcIncidentRow, SvcDevice, SvcCallTicket, SvcHealth, SvcReport, SvcReportQuery, SvcReportRow, SvcCompanyView, SvcAgreementIn, SvcAgreements, SvcAgreementVersion, SvcTerms, SvcActionTpl, SvcActionTpls, SvcChecklistItem, SvcChecklistRow, SvcRunAction, SvcBulkResult, SvcTransferIn, SvcViewQuery, SvcViews, SvcDashboard, SvcDuty, SvcPresence, SvcPresenceEvent, SvcPresenceIn, SvcPresenceTeam, SvcTv, SvcLab, SvcMyDay, SvcMyTimer, SvcTemplateRow, SvcQuote, SvcSettings, SvcVisit, SvcSettingsIn, SvcTechnicians, SvcReplyResult, SvcTask, SvcTaskList, SvcTaskDetail, SvcTaskTemplate, SvcTaskTemplateIn, SvcTaskRecurrences, SvcTaskRecurrenceIn, SvcTaskReport, SvcTaskPrefs, SvcCompanyTasks, SvcDueMode, SvcRemindersMine, SvcTicketCard, SvcTicketList, SvcTicketQuery } from '../types/serviceCalls';
import type {
    CdActivityList, CdAlert, CdCatalogRow, CdChangesList, CdCompanyView, CdCustomerFull, CdCustomerLive, CdCustomerRow, CdField, CdForm, CdInvoicePeriod, CdInvoiceRow, CdLastSync,
    CdMarketplace, CdOperationRow, CdOpResult, CdOverview, CdPlans, CdPreview, CdProduct, CdReportDef, CdReportResult, CdRequestRow, CdSettings, CdSettingsIn, CdSub, CdSubFull, CdUnused,
} from '../types/cdata';
import type { WrEvent, WrSession, WrSessionDetail, WrSettings, WrSettingsIn, WrStatusOut, WrTechnician, WrUser } from '../types/waRelay';

// Interfaces
export interface Token {
    access_token: string;
    token_type: string;
}

export type PermissionLevel = 'none' | 'read' | 'write';

export interface UserGroup {
    id: string;
    name: string;
    is_system: boolean;
    /** The Creator group: every permission, fixed */
    is_superuser: boolean;
    /** Flat {permission_key: level}, keys from GET /rbac/catalog */
    permissions: Record<string, PermissionLevel>;
    user_count?: number | null;
}

export interface PermissionDef {
    key: string;
    label: string;
    description: string;
    levels: PermissionLevel[];
}

export interface PermissionCategory {
    key: string;
    label: string;
    permissions: PermissionDef[];
}

export interface User {
    id: string;
    username: string;
    email: string;
    full_name: string;
    group_id?: string;
    group?: UserGroup;
    is_active: boolean;
    force_password_change: boolean;
    /** Only on /auth/me: computed by the backend, read with checkPermission() */
    is_superuser?: boolean;
    /** Two-factor login through Duo (only Creator can turn it off) */
    mfa_enabled?: boolean;
    permissions?: Record<string, PermissionLevel>;
    /** the groups besides the main one — the permissions of all apply (2026-10-22) */
    extra_groups?: { id: string; name: string; is_superuser?: boolean }[];
    phone?: string | null; city?: string | null; address?: string | null; gender?: string | null;
    /** the internal number on the company PBX (docs/asterisc/), set by an administrator */
    pbx_extension?: string | null;
    /** auto | button | off — what the browser does when a call to this user is answered (stage 6) */
    pbx_popup_mode?: string | null;
    /** '' | 'photo' | 'icon:<key>' (components/Users/avatars.tsx) */
    avatar?: string | null;
    /** a small JPEG data URI */
    photo?: string | null;
}
/** «משימות»: what a person sets on a task */
export interface SvcTaskIn { title: string; description?: string | null; assignee_id?: string | null; due_at?: string | null; priority?: string;
    status?: string; checklist?: (string | { id?: string; text: string; done?: boolean })[]; parent_id?: number | null; due_mode?: SvcDueMode;
    /** «עוד אחראים» — the whole list (owner 2026-12-04) */
    co_assignee_ids?: string[];
    /** sub-tasks made with a new task, each with its people (owner 2026-12-04) */
    subtasks?: { title: string; assignee_id?: string | null; co_assignee_ids?: string[]; due_at?: string | null; due_mode?: SvcDueMode }[] }
export interface ProfileIn { full_name?: string; email?: string; phone?: string; city?: string; address?: string; gender?: string; avatar?: string }
/** «חתימה למיילים» in «הפרופיל שלי» (owner 2026-11-28): `image` a data URI, `preview` the ready HTML (an e-mail gets the picture inline) */
export interface MailSignature { text: string; image: string | null; image_place: string; places: Record<string, string>; set: boolean; preview: string }

export interface ModuleSettings {
    domain_tracking: boolean;
    internal_kms: boolean;
    mail2priority: boolean;
    whatsapp?: boolean;
    wa_relay?: boolean;        // «בוט טכנאים» (2026-10-09)
    firewall?: boolean;        // FortiGate (2026-10-10)
    acronis?: boolean;
    m365?: boolean;
    priority_sync?: boolean;   // employees ↔ Priority (2026-10-08)
    ad?: boolean;              // local Active Directory push (2026-10-08)
    screenconnect?: boolean;   // the computers from ScreenConnect, read-only (2026-10-17)
    telephony?: boolean;       // the company PBX provisioning (2026-11-08), off by default
    service_calls?: boolean;   // «קריאות שירות» — the Priority tickets (2026-11-20), off by default
    voice_ai?: boolean;        // «עוזר קולי» — the AI instead of Shidurit (2026-11-14), off by default
    cdata?: boolean;           // C-Data — Microsoft licences, the live purchasing account (2026-10-22)
    documents?: boolean;       // «ספריית מסמכים» (2026-10-27)
    portfolio: {
        enabled: boolean;
        submodules: { employees: boolean; kb: boolean; network_map: boolean; diagram: boolean };
    };
}

/** The shared Priority connection (backend routers/priority_connection.py) */
export interface PriorityUsageDay { day: string; total: number; modules: Record<string, number> }
export interface PriorityConnection {
    base_url: string; api_user: string; api_pass_set: boolean; is_mock_mode: boolean; configured: boolean; updated_at: string | null;
    used_by: { key: string; label: string; on: boolean; note: string }[];
}

/** «ניהול» → «מודולים ואינטגרציות»: the state of one module (backend services/module_status.py) */
export interface ModuleStatus {
    enabled: boolean;
    state: 'off' | 'setup' | 'idle' | 'warn' | 'error' | 'ok';
    running_state?: ModuleStatus['state'];       // what it would be when on (for a module that is off)
    message: string;
    metrics: { label: string; value: number | string }[];
    configured: boolean;
    last_activity: string | null;
    next_step: string;
    needs: { key: string; label: string; ok: boolean }[];
    updated_at: string | null;
    updated_by: string | null;
}

export interface AuditLog {
    id: string;
    timestamp: string;
    user_id?: string;
    user_name?: string;
    action: string;
    module?: string;
    target_id?: string;
    status: number;
    ip_address?: string;
    details?: Record<string, any> | null;
}

export interface UserCreate {
    username: string;
    email: string;
    /** Temporary: the user must change it at first login */
    password: string;
    full_name?: string;
    group_id: string;
    /** several groups: the first is the main one (2026-10-22) */
    group_ids?: string[];
    /** e-mail the login details to the user (default true) */
    send_email?: boolean;
    /** two-factor (Duo) on from the start — Duo enrolls the phone at the first login */
    mfa_enabled?: boolean;
}

/** Result of sending a login-details e-mail: null = not requested */
export interface MailResult {
    email_sent?: boolean | null;
    email_error?: string | null;
}

export interface MailTemplate {
    key: 'user_welcome' | 'password_reset';
    title: string;
    subject: string;
    body: string;
    custom_subject: boolean;
    custom_body: boolean;
    default_subject: string;
    default_body: string;
    attachment_name: string | null;
    attachment_size: number;
    updated_at: string | null;
    updated_by: string | null;
}

/** No password here: own password via changePassword, others' via resetPassword (Creator only) */
export interface UserUpdate extends ProfileIn {
    full_name?: string;
    email?: string;
    group_id?: string;
    group_ids?: string[];
    is_active?: boolean;
    force_password_change?: boolean;
}

/** saves a downloaded file (a Blob from an API call that carries the token) */
const saveFile = (data: Blob, filename: string) => {
    const url = window.URL.createObjectURL(data);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    window.URL.revokeObjectURL(url);
};

const client = axios.create({
    baseURL: '/api',
});

// Shared instance for every backend call. The session is an httpOnly cookie set by the server (the token never reaches
// this code — security audit 2026-11-06, 2-M3); the header below tells the API this is the portal's own page: it gets the
// cookie at login and a change made with the cookie must carry it (CSRF guard, backend/app/dependencies.get_token_payload).
client.defaults.headers.common['X-Portal-Client'] = 'web';
client.defaults.withCredentials = true;
export const apiClient = client;

export interface Company {
    id: string;
    name: string;
    slug: string;
    is_active: boolean;
    created_at: string;
    parent_id?: string | null;
    employee_settings?: {
        labels?: Record<string, string>;
        hidden?: string[]; // field keys
        custom_fields?: string[]; // keys of extra_data to show as columns
    };
    /** «דף הבית» — v2 (HomeData); companies not opened since the change may still hold v1 blocks */
    portfolio_data?: Partial<HomeData> & Record<string, unknown>;
}

/** Acronis Cyber Protect (read-only, backend routers/acronis.py) */
export interface AcrSettings {
    id: number; name: string; enabled: boolean; datacenter_url: string | null; client_id: string | null; client_secret_is_set: boolean;
    tenant_id: string | null; tenant_name: string | null; tenant_kind: string | null; last_check_at: string | null;
    last_check_ok: boolean | null; last_error: string | null; updated_at: string | null; updated_by: string | null;
}
export interface AcrSettingsIn { name?: string; enabled: boolean; datacenter_url: string; client_id: string; client_secret?: string }
export interface AcrConnection extends AcrSettings { customers: number; devices: number }
export interface AcrTenant { id: string; name: string; kind: string; enabled?: boolean; parent_id?: string; customer_type?: string; mfa_status?: string; created_at?: string }
export interface AcrRequest { at: string | null; method: string; path: string; status: number | null; ms: number | null; tenant_scope: string | null; error: string | null; source: string | null; user: string | null; connection?: string | null }

/** Remote access («ניהול» → «גישה מרחוק», backend services/remote_access.py, docs/REMOTE_ACCESS.md) */
export interface RemoteAccessSettings {
    enabled: boolean; tunnel_port: number; direct_url: string; tunnel_url: string; links_via: 'direct' | 'tunnel';
    team_domain: string; audiences: string[]; verify_every_request: boolean; bypass_paths: string[];
    sso_enabled: boolean; sso_match: 'email' | 'username'; sso_groups: string[]; trust_cf_mfa: boolean; sso_tunnel_only: boolean;
    sso_session_hours: number; logout_via_access: boolean; sso_fallback_form: boolean; trusted_proxies: string[]; leeway_seconds: number;
    mode?: 'off' | 'hybrid' | 'cloudflare_only'; direct_lock?: boolean; direct_allow?: string[]; cf?: RaCfState; has_cf_token?: boolean;
}
export interface RemoteAccessOut { settings: RemoteAccessSettings; groups: { id: string; name: string }[]; nginx_managed: boolean; server_names: string[];
    root?: string; portal_url?: string | null; https_port?: number }
/** What the setup wizard made in Cloudflare (services/cloudflare_setup.py) */
export interface RaCfState {
    account_id?: string; zone_id?: string; host?: string; mode?: string; tunnel_id?: string; app_id?: string; idps?: string[];
    emails?: string[]; domains?: string[]; bypass_ids?: Record<string, string>; dns_replaced?: { type: string; content: string }[];
    editor_bypass_id?: string;
}
export interface ReleaseMailOut {
    settings: { enabled: boolean; recipients: string }; last_version: string | null; last_at: string | null; current: string; has_notes: boolean;
    history: { version: string; at: string; to: string[]; ok: boolean; error: string | null; test?: boolean }[];
    versions: { version: string; date: string | null; title: string | null; counts: Record<string, number> }[]; default_recipients: string[];
}
/** The diagram editor through Cloudflare (services/editor_path.py) */
export interface RaEditorPath {
    applies: boolean; host: string | null; has_token: boolean; account_id: string | null; made: boolean;
    auto: { at?: string; ok?: boolean; by?: string; message?: string };
    check: { ok: boolean; blocked?: boolean; message: string } | null;
}
export interface RaStep { key: string; label: string; ok: boolean; message: string }
export interface RaCheckItem { label: string; ok: boolean; message: string }
export interface RaConnect { accounts: { id: string; name: string }[]; zones: { id: string; name: string; account_id: string | null }[]; cf: RaCfState }
export interface RaCheck {
    permissions: RaCheckItem[]; idps: { id: string; name: string; type: string }[]; team: string | null; team_error?: string;
    dns: { records: { id: string; type: string; content: string; proxied: boolean }[] } | null; dns_error?: string;
    users: { username: string; name: string | null; email: string }[];
}
export interface RaPush { company_id: string; company: string | null; portal_host: string | null; last_push_at: string | null; ok: boolean }
export interface RaMigrate {
    portal_url: string | null; tunnel_url: string; portal_url_ok: boolean; firewalls: RaPush[]; ad: RaPush[];
    m365: { client_id: string | null; redirect: string | null; link: string | null };
}
export interface RaMetaBot { key: string; label: string; path: string; app_id: string | null; callback: string | null; override: string | null; error: string | null }
export interface RemoteAccessMe {
    ingress: 'tunnel' | 'direct'; client_ip: string | null; peer: string | null; peer_trusted: boolean; header_present: boolean; enabled: boolean;
    claims: Record<string, unknown> | null; error: string | null; matched_user: string[] | null; decisions: string[];
}
export interface RemoteLogin { at: string | null; action: string; user: string | null; ip: string | null; method: string | null; reason: string | null; cf_email: string | null }
export interface SsoStatus { ingress: 'tunnel' | 'direct'; sso: boolean; email: string | null; logout_url: string | null; fallback_form: boolean }

/** Outgoing mail («ניהול» → «דואר יוצא», backend services/system_mail.py) */
export type SmtpSecurity = 'starttls' | 'ssl' | 'none';

export interface SmtpServer {
    configured: boolean;
    id?: string | null;
    company_id?: string | null;
    host?: string | null;
    port?: number | null;
    security: SmtpSecurity;
    username?: string | null;
    is_password_set: boolean;
    verify_certs: boolean;
    sender_email?: string | null;
    sender_name?: string | null;
    recipients?: string | null;
}

export interface SmtpServerIn {
    host: string;
    port: number;
    security: SmtpSecurity;
    username?: string | null;
    password?: string | null;   // empty = keep the stored one
    clear_password?: boolean;
    verify_certs: boolean;
    sender_email: string;
    sender_name?: string | null;
    recipients?: string | null;
}

export interface MailOverview {
    system: SmtpServer;
    usage: { key: string; label: string; source: 'system' | 'domain_module' | 'own' }[];
}

export interface CompanyUsage {
    employees: number; articles: number; kb_folders: number;
    notes: number; topologies: number; diagrams: number; children: number;
}

/** Excel import of companies (backend services/company_import.py, docs/PORTFOLIO_HOME.md § Импорт) */
export interface CoImportTarget { target: string; reason: 'saved' | 'label' | 'alias' | 'content' | 'empty' | 'new'; label: string; type: string; section: string }
export interface CoImportPreview {
    filename: string; sheets: string[]; sheet: string; header_row: number; rows: number;
    columns: ({ index: number; header: string; samples: string[]; filled: number } & CoImportTarget)[];
    catalog: {
        props: { key: string; label: string }[]; fields: { key: string; section: string; label: string; type: string }[];
        contacts: { key: string; label: string }[]; sections: string[]; default_section: string;
    };
}
export interface CoImportOptions {
    sheet?: string; header_row?: number; mapping: { index: number; target: string; label?: string; type?: string; section?: string }[];
    mode: 'skip' | 'update'; dry_run: boolean; remember: boolean; add_to_template: boolean; template_id?: number | null;
}
export interface CoImportResult {
    dry_run: boolean; counts: { create: number; update: number; skip: number; error: number }; total_rows: number; warnings: number;
    rows: { row: number; name: string; action: 'create' | 'update' | 'skip' | 'error'; reason: string; problems: string[] }[]; new_fields: string[];
}

export interface SystemOverview {
    version: string;
    portal_url: string | null;
    companies: { total: number; inactive: number };
    users: { active: number; mfa: number };
    smtp: { configured: boolean; host: string | null; sender: string | null };
    backup: { auto: boolean; day: number; hour: number; last: { filename: string; created_at: string; size: number } | null };
    tls: { https: boolean; not_after: string | null; domains: string[] | null };
    duo: { enabled: boolean };
    remote?: { enabled: boolean; sso_enabled: boolean; tunnel_url: string };
    redis: boolean;
    is_superuser: boolean;
}

/** a column-view template: portable column references (b = built-in key, p = Priority column, l = field label) */
export interface EmpViewTemplate { id: string; name: string; columns: ({ b?: string; p?: string; l?: string })[]; by?: string; at?: string }

/** the FortiOS block options (backend routers/firewall.CliIn); vdoms = the VDOM names of a multi-VDOM FortiGate (null = one VDOM) */
export interface FwCliBody { syntax: string; hour?: number | null; events: boolean; vdoms?: string[] | null; label?: string | null }

/** one item of the bell (backend services/notifications.py) */
export interface AppNotification { key: string; kind: 'firewall' | 'module' | 'employees' | 'procedures' | 'domains' | 'cdata'; module?: string; severity: 'warn' | 'error'; title: string; text: string; link: string; at: string | null }

/** the two WhatsApp bots (backend services/whatsapp/bot_stats.py) */
export type BotBase = 'whatsapp' | 'wa-relay';
export interface BotLimits { daily_people?: number | null; daily_messages?: number | null; monthly_messages?: number | null; note?: string }
export interface BotStats {
    counts: { h24: number; today: number; d7: number; d30: number; month: number; total: number; failed_24h: number; templates_24h: number; template_people_24h: number; people_24h: number };
    limits: { provider: string; manual: BotLimits;
        meta: { tier: string | null; tier_he: string | null; quality: string | null; quality_he: string | null; throughput: string | null; name_status: string | null;
            verified_name: string | null; display_phone: string | null; at: string | null; error?: string | null } | null;
        rows: { key: string; label: string; used: number; limit: number | null; pct: number | null; source: 'meta' | 'manual'; hint: string }[] };
    files: { files: number; with_content: number; bytes: number; oldest: string | null };
}

export interface Employee {
    id: string;
    company_id: string;
    full_name: string;
    email?: string;
    work_phone?: string;
    mobile_phone?: string;
    position?: string;
    username?: string;
    extra_data?: Record<string, any>;
    terminated_date?: string;
    /** waiting for deletion (Priority sync) — removed at this time unless cancelled */
    delete_due_at?: string | null;
    priority_linked?: boolean;
    source?: string | null;
    /** from Microsoft 365, waiting for the approval before Priority */
    m365_pending?: { new?: boolean; fields?: string[]; status?: boolean; at?: string; approved?: { by?: string; at?: string } } | null;
    /** changes waiting for «שליחה ל-Priority» on a Priority-linked employee (the fields show Priority's values);
     *  conflict = the portal and Priority differ (a person chooses, with the explanation); refused = Priority's answer */
    proposed?: Record<string, { new: unknown; src: string; at: string; dismissed?: boolean; conflict?: { priority: unknown; why: string }; refused?: string }> | null;
    /** «סיסמה לאתר» is kept (the value only through getSitePassword, portfolio.employee_passwords) */
    has_site_password?: boolean;
    /** what waits for «סנכרון ... ל-Priority»: fields / approved / new / password / status (backend employee_identity.priority_changes) */
    priority_changes?: string[];
    /** a new password not yet sent to Priority */
    site_password_dirty?: boolean;
    /** waits but will not go, and why (backend employee_identity.outbox, 2026-10-19) */
    priority_blocked?: { kind: string; blocked: string; columns?: string[] }[];
    /** the last refusal of Priority {at, text} */
    priority_error?: { at: string; text: string } | null;
    /** open «הצעות קישור» of this employee */
    link_suggestions?: number;
    /** «מוסתרים» (deleted = hidden for good) — only in the hidden list */
    hidden_at?: string | null;
    hidden_by?: string | null;
    hidden_reason?: string | null;
}

/** «הצעת קישור» (backend services/employee_links.py): two rows / an employee and a Priority contact that look alike */
export interface EmpSide { id?: string; name: string; email: string; phone: string; position: string; label: string; inactive: boolean; linked?: boolean; source?: string;
    /** next to an Excel row: where «העובד הקיים» came from («Microsoft 365», «Priority»…) */
    origin?: string | null }
export interface EmpSuggestion { id: string; kind: 'employee' | 'contact'; matched_by: string; how: string; why: string; employee: EmpSide; other: EmpSide; created_at: string | null }
export interface EmpMergeField {
    key: string; label: string; priority: string | null; state: 'same' | 'filled' | 'conflict';
    values: { side: string; label: string; value: string }[]; choice: string; explain?: string;
    /** «ריק» may be chosen (owner 2026-11-27) — the choice is then `EMPTY_SIDE` */
    can_empty?: boolean;
    /** why «ריק» may not be chosen (a required field, the full name, a column only Priority sets) — the radio is shown disabled */
    empty_why?: string | null;
}
export interface EmpMergePreview {
    blocked: string | null; keep: string; sides: (EmpSide & { id: string })[]; fields: EmpMergeField[]; status: EmpMergeField | null;
    notes: string[]; conflicts: number; why?: string; suggestion?: string;
}
/** «נהלי עבודה» (backend routers/work_procedures.py, 2026-10-21) */
export type WpLevel = 'critical' | 'important' | 'other';
export interface WorkProcedure {
    id: string; company_id: string; level: WpLevel; title: string; order: number; updated_at: string | null; updated_by: string | null;
    confirm_due_at: string | null; has_quiz: boolean; can_edit: boolean;
    /** a procedure of the company's main company (owner 2026-11-26) — read-only here */
    inherited?: { company_id: string; company: string } | null;
    my: { status: 'pending' | 'confirmed' | 'question'; comment: string | null; attempts: number } | null;
    confirmations?: { total: number; confirmed: number; question: number; pending: number };
    content?: string; confirm_quiz?: { q: string; options: string[]; correct?: number }[]; assignees?: string[];
}
export interface WorkProcedureIn {
    level?: WpLevel; title?: string; content?: string; assignees?: string[]; confirm_due_at?: string | null; clear_due?: boolean;
    confirm_quiz?: { q: string; options: string[]; correct?: number }[] | null; reconfirm?: boolean;
}
export interface WpConfirmation { id: string; user_id: string; user_name: string; status: string; comment: string | null; assigned_at: string | null;
    responded_at: string | null; reminded_at: string | null; quiz_attempts: number }
export interface EmpHistoryRow {
    id: number; at: string | null; source: string; actor: string | null; action: string;
    changes: { field: string; label: string; old: string; new: string }[]; note: string | null;
}
export interface EmpWaiting { m365: number; ad: number; uses_priority: boolean; changes: number; blocked: number; hidden: number; suggestions: number }

export interface KnowledgeFolder {
    id: string;
    company_id: string;
    parent_id?: string;
    name: string;
    is_pinned: boolean;
    order: number;
    /** sidebar palette key (components/KnowledgeBase/folderColors.tsx); empty = blue */
    color?: string | null;
    created_at: string;
    updated_at?: string;
}

export interface KnowledgeArticle {
    id: string;
    company_id: string;
    folder_id?: string;
    title: string;
    content: string;
    tags: string[];
    is_pinned?: boolean;
    order?: number;
    created_at: string;
    updated_at?: string;
    images_count?: number;
    warnings?: string[]; // import only
    attachments_count?: number;
    related_articles?: { id: string; title: string; updated_at: string }[];
    updated_by?: string | null;
}

export interface ArticleSearchResult extends KnowledgeArticle {
    company_name: string;
}

export interface ArticleVersionList {
    id: string;
    version_number: number;
    created_at: string;
    created_by_name: string;
    change_summary: string;
}

export interface ArticleVersion extends ArticleVersionList {
    article_id: string;
    title: string;
    content: string;
    tags: string[];
    created_by?: string;
}

export interface ArticleCreate {
    title: string;
    content?: string;
    tags?: string[];
    order?: number;
    folder_id?: string;
    related_article_ids?: string[];
}

export interface ArticleUpdate {
    title?: string;
    content?: string;
    tags?: string[];
    is_pinned?: boolean;
    order?: number;
    folder_id?: string;
    change_summary?: string;
    related_article_ids?: string[];
}

export interface BatchExportRequest {
    article_ids: string[];
    format: 'word' | 'pdf';
}

export interface KBTreeResponse {
    folders: KnowledgeFolder[];
    articles: KnowledgeArticle[];
}

export interface KBItemOrderUpdate {
    id: string;
    item_type: 'article' | 'folder';
    order: number;
    parent_id?: string;
    is_pinned?: boolean;
}

export interface CompanyNote {
    id: string;
    company_id: string;
    title: string;
    content: string;
    color: string;
    position_x: number;
    position_y: number;
    created_at: string;
    updated_at?: string;
    created_by?: string;
}

export interface NoteCreate {
    title?: string;
    content?: string;
    color?: string;
    position_x?: number;
    position_y?: number;
}

export interface NoteUpdate {
    title?: string;
    content?: string;
    color?: string;
    position_x?: number;
    position_y?: number;
}

export interface ArticleAttachment {
    id: string;
    article_id: string;
    filename: string;
    file_size: number;
    mime_type: string;
    uploaded_at: string;
    uploaded_by?: string;
}

// Domain Monitoring Types: src/types/domain.ts
export type { Domain, DomainSettings, DomainRecipient } from '../types/domain';

export const api = {
    // Companies
    getCompany: (id: string) => client.get<Company>(`/companies/${id}`).then(r => r.data),
    getCompanies: () => client.get<Company[]>('/companies/').then(r => r.data),
    createCompany: (data: Partial<Company>) => client.post<Company>('/companies/', data).then(r => r.data),
    updateCompany: (id: string, data: Partial<Company>) => client.put<Company>(`/companies/${id}`, data).then(r => r.data),
    deleteCompany: (id: string) => client.delete(`/companies/${id}`).then(r => r.data),

    // SMTP
    getCompaniesStats: () => client.get<{ company_id: string; employees: number; articles: number; tickets: number }[]>('/companies/stats').then(r => r.data),
    getCompanyUsage: (id: string) => client.get<CompanyUsage>(`/companies/${id}/usage`).then(r => r.data),
    downloadCompaniesTemplate: async () => {
        const r = await client.get('/companies/import-template', { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'companies-template.xlsx';
        a.click();
        window.URL.revokeObjectURL(url);
    },

    // Outgoing mail («ניהול» → «דואר יוצא»)
    getMailOverview: () => client.get<MailOverview>('/smtp/overview').then(r => r.data),
    getSystemOverview: () => client.get<SystemOverview>('/system/overview').then(r => r.data),

    // Global SMTP
    getGlobalSmtp: () => client.get<SmtpServer>('/smtp/global').then(r => r.data),
    saveGlobalSmtp: (data: SmtpServerIn) => client.put<SmtpServer>('/smtp/global', data).then(r => r.data),
    testGlobalSmtp: (data: { server?: SmtpServerIn | null; to?: string | null }) =>
        client.post<{ ok: boolean; to: string; message: string }>('/smtp/global/test', data).then(r => r.data),

    // Employees
    getEmployees: (companyId: string, scope?: 'hidden' | 'all') =>
        client.get<Employee[]>(`/companies/${companyId}/employees/`, { params: scope ? { scope } : {} }).then(r => r.data),
    // «הצעות קישור», «איחוד», contradictions, «מוסתרים» (owner 2026-10-19, routers/employees.py)
    employeeSuggestions: (companyId: string) => client.get<EmpSuggestion[]>(`/companies/${companyId}/employees/suggestions`).then(r => r.data),
    suggestionPreview: (companyId: string, sid: string) =>
        client.get<EmpMergePreview>(`/companies/${companyId}/employees/suggestions/${sid}/preview`).then(r => r.data),
    suggestionMerge: (companyId: string, sid: string, choices: Record<string, string>) =>
        client.post<{ id: string; name: string; proposals: string[] }>(`/companies/${companyId}/employees/suggestions/${sid}/merge`, { choices }).then(r => r.data),
    suggestionReject: (companyId: string, sid: string) =>
        client.post<{ ok: boolean; created: string | null }>(`/companies/${companyId}/employees/suggestions/${sid}/reject`).then(r => r.data),
    mergePreview: (companyId: string, ids: string[]) =>
        client.post<EmpMergePreview>(`/companies/${companyId}/employees/merge/preview`, { ids }).then(r => r.data),
    mergeEmployees: (companyId: string, ids: string[], choices: Record<string, string>) =>
        client.post<{ id: string; name: string; proposals: string[] }>(`/companies/${companyId}/employees/merge`, { ids, choices }).then(r => r.data),
    resolveEmployeeConflict: (companyId: string, id: string, column: string, keep: 'portal' | 'priority') =>
        client.post<{ ok: boolean }>(`/companies/${companyId}/employees/${id}/resolve`, { column, keep }).then(r => r.data),
    restoreEmployee: (companyId: string, id: string) => client.post<Employee>(`/companies/${companyId}/employees/${id}/restore`).then(r => r.data),
    deleteEmployeePermanently: (companyId: string, id: string) =>
        client.delete<{ ok: boolean }>(`/companies/${companyId}/employees/${id}/permanent`).then(r => r.data),

    createEmployee: (companyId: string, employee: Partial<Employee>) =>
        client.post<Employee>(`/companies/${companyId}/employees/`, employee).then(r => r.data),

    updateEmployee: (companyId: string, employeeId: string, employee: Partial<Employee>) =>
        client.put<Employee>(`/companies/${companyId}/employees/${employeeId}`, employee).then(r => r.data),

    deleteEmployee: (companyId: string, employeeId: string) =>
        client.delete<EmployeeDeleteResult>(`/companies/${companyId}/employees/${employeeId}`).then(r => r.data),
    bulkDeleteEmployees: (companyId: string, employeeIds: string[]) =>
        client.post<EmployeeDeleteResult>(`/companies/${companyId}/employees/bulk-delete/`, { ids: employeeIds }).then(r => r.data),

    // Employees ↔ Priority contacts (routers/priority_sync.py)
    psSettings: () => client.get<PsSettings>('/priority-sync/settings').then(r => r.data),
    psSaveSettings: (options: PsOptions) => client.put<{ options: PsOptions }>('/priority-sync/settings', { options }).then(r => r.data),
    psCompanies: () => client.get<{ enabled: boolean; interval_hours: number; mode: string; companies: PsCompany[] }>('/priority-sync/companies').then(r => r.data),
    psSetCompany: (companyId: string, enabled: boolean) => client.put(`/priority-sync/companies/${companyId}`, { enabled }).then(r => r.data),
    psCompanyState: (companyId: string) => client.get<PsCompanyState>(`/priority-sync/company/${companyId}`).then(r => r.data),
    psCheck: (companyId: string) => client.post<PsRun>(`/priority-sync/company/${companyId}/check`).then(r => r.data),
    psRun: (companyId: string) => client.post<{ queued: boolean }>(`/priority-sync/company/${companyId}/run`).then(r => r.data),
    psRuns: (companyId?: string) => client.get<PsRun[]>('/priority-sync/runs', { params: companyId ? { company: companyId } : {} }).then(r => r.data),
    psRunDetail: (id: number) => client.get<PsRun>(`/priority-sync/runs/${id}`).then(r => r.data),
    psDeletions: (status?: string, companyId?: string) =>
        client.get<PsDeletion[]>('/priority-sync/deletions', { params: { ...(status ? { status } : {}), ...(companyId ? { company: companyId } : {}) } }).then(r => r.data),
    psCancelDeletion: (id: string) => client.post<PsDeletion>(`/priority-sync/deletions/${id}/cancel`).then(r => r.data),
    // the approval of what M365 / AD brought (generic) and the AD push of a company (routers/ad_sync.py)
    psApprovalPlan: (companyId: string, source?: 'm365' | 'ad', fresh = false) =>
        client.get<M365Plan>(`/priority-sync/company/${companyId}/approval`, { params: { ...(source ? { source } : {}), ...(fresh ? { fresh: true } : {}) } }).then(r => r.data),
    employeesWaiting: (companyId: string) => client.get<EmpWaiting>(`/companies/${companyId}/employees/waiting`).then(r => r.data),
    /** «שליחה ל-Priority» runs in Celery (2026-10-20): the answer comes at once, or the job is asked every 2 s (up to 5 min) */
    pushEmployeeProposals: async (companyId: string, ids: string[]) => {
        type PushAnswer = { status?: string; job?: string; counts: Record<string, number>; rows: { name: string; action: string; status: string; message: string }[] };
        let data = (await client.post<PushAnswer>(`/companies/${companyId}/employees/proposals/push`, { ids })).data;
        const started = Date.now();
        while (data.status === 'running' && data.job && Date.now() - started < 300000) {
            await new Promise(r => setTimeout(r, 2000));
            data = (await client.get<PushAnswer>(`/companies/${companyId}/employees/proposals/push/${data.job}`)).data;
        }
        if (data.status === 'running') throw new Error('השליחה עדיין רצה ברקע — התוצאה תופיע בהיסטוריה של העובדים');
        return data;
    },
    /** «סיסמה חדשה למסומנים» (2026-10-20): the passwords wait for «שליחה ל-Priority»; never returned */
    /** «גישה לאתר הלקוחות» for the marked ones (2026-10-22): written to Priority per employee; already so / not in Priority — no call */
    bulkSiteAccess: (companyId: string, ids: string[], value: boolean) =>
        client.post<{ done: number; same: number; skipped: string[]; failed: { name: string; error: string }[] }>(
            `/companies/${companyId}/employees/site-access`, { ids, value }, { timeout: 300000 }).then(r => r.data),
    newEmployeePasswords: (companyId: string, ids: string[]) =>
        client.post<{ count: number; ids: string[] }>(`/companies/${companyId}/employees/passwords`, { ids }).then(r => r.data),
    // «נהלי עבודה»
    wpList: (cid: string) => client.get<WorkProcedure[]>(`/companies/${cid}/work-procedures`).then(r => r.data),
    wpGet: (cid: string, id: string) => client.get<WorkProcedure>(`/companies/${cid}/work-procedures/${id}`).then(r => r.data),
    wpCreate: (cid: string, body: WorkProcedureIn) => client.post<WorkProcedure>(`/companies/${cid}/work-procedures`, body).then(r => r.data),
    wpUpdate: (cid: string, id: string, body: WorkProcedureIn) => client.put<WorkProcedure>(`/companies/${cid}/work-procedures/${id}`, body).then(r => r.data),
    wpDelete: (cid: string, id: string) => client.delete(`/companies/${cid}/work-procedures/${id}`).then(r => r.data),
    wpOrder: (cid: string, items: { id: string; level: WpLevel; order: number }[]) => client.put(`/companies/${cid}/work-procedures/order`, items).then(r => r.data),
    wpConfirmations: (cid: string, id: string) => client.get<WpConfirmation[]>(`/companies/${cid}/work-procedures/${id}/confirmations`).then(r => r.data),
    wpConfirm: (cid: string, id: string, body: { status: 'confirmed' | 'question'; comment?: string; answers?: number[] }) =>
        client.post<{ ok: boolean; status: string; wrong?: number[]; attempts?: number }>(`/companies/${cid}/work-procedures/${id}/confirm`, body).then(r => r.data),
    wpRemind: (cid: string, id: string) => client.post<{ sent: number }>(`/companies/${cid}/work-procedures/${id}/remind`).then(r => r.data),
    wpAssignable: () => client.get<{ id: string; name: string; username: string; group_id?: string | null; group?: string | null }[]>('/work-procedures/assignable-users').then(r => r.data),
    employeeHistory: (companyId: string, id: string) =>
        client.get<EmpHistoryRow[]>(`/companies/${companyId}/employees/${id}/history`).then(r => r.data),
    discardEmployeeProposals: (companyId: string, ids: string[], columns?: string[]) =>
        client.post<{ employees: number }>(`/companies/${companyId}/employees/proposals/discard`, { ids, columns }).then(r => r.data),
    psApprove: (companyId: string, ids: string[]) =>
        client.post<{ id: number; custname: string; counts: Record<string, number>; rows: M365PushRun['rows'] }>(`/priority-sync/company/${companyId}/approve`, { employee_ids: ids }).then(r => r.data),
    psApprovals: (companyId: string) => client.get<M365PushRun[]>(`/priority-sync/company/${companyId}/approvals`).then(r => r.data),
    adState: (companyId: string) => client.get<AdState>(`/ad-sync/company/${companyId}`).then(r => r.data),
    adSave: (companyId: string, enabled: boolean, options: AdOptions) => client.put<AdState>(`/ad-sync/company/${companyId}`, { enabled, options }).then(r => r.data),
    adNewToken: (companyId: string) => client.post<{ token: string; install: string; portal_url: string; state: AdState }>(`/ad-sync/company/${companyId}/token`).then(r => r.data),
    adRevoke: (companyId: string) => client.delete<AdState>(`/ad-sync/company/${companyId}/token`).then(r => r.data),
    adUnpin: (companyId: string) => client.post<AdState>(`/ad-sync/company/${companyId}/unpin`).then(r => r.data),
    adRefreshEnvironment: (companyId: string) => client.post<AdState>(`/ad-sync/company/${companyId}/environment/refresh`).then(r => r.data),
    adCompanies: () => client.get('/ad-sync/companies').then(r => r.data),
    adUsers: (companyId: string) => client.get<AdUserRow[]>(`/ad-sync/company/${companyId}/users`).then(r => r.data),
    adDisconnect: (companyId: string, purgeUsers: boolean) =>
        client.post<{ purged_users: number; state: AdState }>(`/ad-sync/company/${companyId}/disconnect`, { purge_users: purgeUsers }).then(r => r.data),
    adUninstallScript: async (companyId: string) => {
        const r = await client.get(`/ad-sync/company/${companyId}/uninstall-script`, { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'cloudapps-ad-remove.ps1';
        a.click();
        window.URL.revokeObjectURL(url);
    },
    adReapply: (companyId: string) => client.post<Record<string, number | string>>(`/ad-sync/company/${companyId}/reapply`).then(r => r.data),
    adScript: async (companyId: string) => {
        const r = await client.get(`/ad-sync/company/${companyId}/script`, { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'cloudapps-ad-sync.ps1';
        a.click();
        window.URL.revokeObjectURL(url);
    },
    psCustomers: (q: string, force = false) => client.get<{ total: number; items: PsCustomer[] }>('/priority-sync/customers', { params: { q, force } }).then(r => r.data),
    psSetCustname: (companyId: string, custname: string | null) => client.put<{ custname: string | null }>(`/priority-sync/companies/${companyId}/custname`, { custname }).then(r => r.data),
    psMatch: (includeInactive: boolean, force = false) => client.get<PsMatch>('/priority-sync/customers/match', { params: { include_inactive: includeInactive, force } }).then(r => r.data),
    psParents: (rows: { custname: string; parent_company_id?: string | null; parent_custname?: string | null }[], dryRun = false) =>
        client.post<PsApplyResult[]>('/priority-sync/customers/parents', { rows, dry_run: dryRun }).then(r => r.data),
    psRefreshCustomers: () => client.post<{ customers: number; fetched_at: string | null }>('/priority-sync/customers/refresh').then(r => r.data),
    psUsage: () => client.get<{ days: PsUsageDay[]; customers_fetched_at: string | null }>('/priority-sync/usage').then(r => r.data),
    // cancel / move a company's link to a Priority customer (priority_sync.relink; custname null = cancel)
    psRelink: (companyId: string, custname: string | null) =>
        client.post<{ ok: boolean; custname: string | null; moved_from: string | null }>('/priority-sync/customers/relink', { company_id: companyId, custname }).then(r => r.data),
    psApply: (rows: { custname: string; action: string; company_id?: string | null; rename?: boolean }[], first: string, dryRun: boolean) =>
        client.post<PsApplyResult[]>('/priority-sync/customers/apply', { rows, first, dry_run: dryRun }).then(r => r.data),
    psCustSync: (companyIds: string[] | null, dryRun: boolean, refresh = true) =>
        client.post<PsApplyResult[] | { queued: boolean }>('/priority-sync/customers/sync', { company_ids: companyIds, dry_run: dryRun, refresh }).then(r => r.data),

    // Employee field schema and the import wizard (components/Employees/*)
    getEmployeeSettings: (companyId: string) =>
        client.get<EmpSettings>(`/companies/${companyId}/employees/settings`).then(r => r.data),
    // «עובדים» column-view templates for every company (backend routers/employee_view_templates.py)
    listEmployeeViewTemplates: () => client.get<EmpViewTemplate[]>('/employee-view-templates').then(r => r.data),
    saveEmployeeViewTemplate: (body: { name: string; company_id: string; columns: string[]; apply_all: boolean; main: boolean }) =>
        client.post<{ template: EmpViewTemplate; companies?: number; skipped?: number }>('/employee-view-templates', body).then(r => r.data),
    applyEmployeeViewTemplate: (id: string, companyId: string | null, main: boolean) =>
        client.post<{ companies: number; skipped: number; settings?: EmpSettings }>(`/employee-view-templates/${id}/apply`, { company_id: companyId, main }).then(r => r.data),
    deleteEmployeeViewTemplate: (id: string) => client.delete(`/employee-view-templates/${id}`).then(r => r.data),
    saveEmployeeViews: (companyId: string, views: { id: string; name: string; columns: string[] }[], default_view: string) =>
        client.put<EmpSettings>(`/companies/${companyId}/employees/views`, { views, default_view }).then(r => r.data),
    saveEmployeeSettings: (companyId: string, settings: EmpSettings) =>
        client.put<{ settings: EmpSettings; purged_employees: number }>(`/companies/${companyId}/employees/settings`, settings).then(r => r.data),
    // «סיסמה לאתר» / «איש קשר ראשי לשירות» (backend routers/employee_site.py)
    getSitePassword: (companyId: string, id: string) =>
        client.get<{ password: string | null; dirty: boolean }>(`/companies/${companyId}/employees/${id}/password`).then(r => r.data),
    newSitePassword: (companyId: string, id: string, push = false) =>
        client.post<{ password: string; dirty: boolean }>(`/companies/${companyId}/employees/${id}/password`, { push }).then(r => r.data),
    pushSitePassword: (companyId: string, id: string) =>
        client.post<{ dirty: boolean }>(`/companies/${companyId}/employees/${id}/password/push`).then(r => r.data),
    setServiceMain: (companyId: string, id: string, value: boolean) =>
        client.post<{ value: boolean }>(`/companies/${companyId}/employees/${id}/service-main`, { value }).then(r => r.data),
    setVip: (companyId: string, id: string, value: boolean) =>
        client.post<{ value: boolean }>(`/companies/${companyId}/employees/${id}/vip`, { value }).then(r => r.data),
    setSiteAccess: (companyId: string, id: string, value: boolean) =>
        client.post<{ value: boolean }>(`/companies/${companyId}/employees/${id}/site-access`, { value }).then(r => r.data),
    bulkEmployeeStatus: (companyId: string, ids: string[], terminatedDate: string | null) =>
        client.post<{ updated: number }>(`/companies/${companyId}/employees/bulk-status`, { ids, terminated_date: terminatedDate }).then(r => r.data),
    previewEmployeeImport: (companyId: string, file: File, sheet?: string | null, headerRow?: number | null) => {
        const form = new FormData();
        form.append('file', file);
        if (sheet) form.append('sheet', sheet);
        if (headerRow) form.append('header_row', String(headerRow));
        return client.post<EmpImportPreview>(`/companies/${companyId}/employees/import/preview`, form).then(r => r.data);
    },
    employeeDevices: (companyId: string) => client.get<EmpDevices>(`/companies/${companyId}/employees/devices`).then(r => r.data),
    /** 409 {detail: {code: 'device_taken', computer, employees}} — the computer is someone else's: ask share / move */
    linkEmployeeDevice: (companyId: string, employeeId: string, sessionId: string, mode?: 'share' | 'move') =>
        client.post<{ ok: boolean; moved_from: string[] }>(`/companies/${companyId}/employees/devices/link`, { employee_id: employeeId, session_id: sessionId, mode }).then(r => r.data),
    unlinkEmployeeDevice: (companyId: string, employeeId: string, sessionId: string) =>
        client.post(`/companies/${companyId}/employees/devices/unlink`, { employee_id: employeeId, session_id: sessionId }).then(r => r.data),
    pairAcronis: (companyId: string, sessionId: string, resourceId: string | null) =>
        client.put(`/companies/${companyId}/employees/devices/acronis`, { session_id: sessionId, resource_id: resourceId }).then(r => r.data),
    runEmployeeImport: (companyId: string, file: File, options: EmpImportOptions) => {
        const form = new FormData();
        form.append('file', file);
        form.append('options', JSON.stringify(options));
        return client.post<EmpImportResult>(`/companies/${companyId}/employees/import`, form).then(r => r.data);
    },
    downloadEmployeeTemplate: async (companyId: string) => {
        const r = await client.get(`/companies/${companyId}/employees/import/template`, { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'employees_template.xlsx';
        a.click();
        window.URL.revokeObjectURL(url);
    },

    previewCompanyImport: (file: File, sheet?: string | null, headerRow?: number | null, templateId?: number | null) => {
        const form = new FormData();
        form.append('file', file);
        if (templateId) form.append('template_id', String(templateId));
        if (sheet) form.append('sheet', sheet);
        if (headerRow) form.append('header_row', String(headerRow));
        return client.post<CoImportPreview>('/companies/import/preview', form).then(r => r.data);
    },
    runCompanyImport: (file: File, options: CoImportOptions) => {
        const form = new FormData();
        form.append('file', file);
        form.append('options', JSON.stringify(options));
        return client.post<CoImportResult>('/companies/import', form).then(r => r.data);
    },

    /** columns: the field keys of the chosen view, in its order (none = the visible fields) */
    exportEmployees: async (companyId: string, format: 'excel' | 'csv' = 'excel', columns?: string[]) => {
        const response = await client.get(`/companies/${companyId}/employees/export`, {
            params: { format, ...(columns?.length ? { columns: columns.join(',') } : {}) },
            responseType: 'blob'
        });
        // Create download link
        const url = window.URL.createObjectURL(new Blob([response.data]));
        const link = document.createElement('a');
        link.href = url;
        const disposition = String(response.headers['content-disposition'] || '');
        const name = /filename=([^;]+)/.exec(disposition)?.[1]?.replace(/"/g, '').trim();
        link.setAttribute('download', name || `employees.${format === 'csv' ? 'csv' : 'xlsx'}`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
    },

    // Knowledge Base
    getArticles: async (companyId: string) => {
        const response = await client.get<KnowledgeArticle[]>(`/companies/${companyId}/articles`);
        return response.data;
    },
    getArticle: async (companyId: string, articleId: string) => {
        const response = await client.get<KnowledgeArticle>(`/companies/${companyId}/articles/${articleId}`);
        return response.data;
    },
    createArticle: async (companyId: string, data: ArticleCreate) => {
        const response = await client.post<KnowledgeArticle>(`/companies/${companyId}/articles`, data);
        return response.data;
    },
    updateArticle: async (companyId: string, articleId: string, data: ArticleUpdate) => {
        const response = await client.put<KnowledgeArticle>(`/companies/${companyId}/articles/${articleId}`, data);
        return response.data;
    },
    deleteArticle: async (companyId: string, articleId: string) => {
        await client.delete(`/companies/${companyId}/articles/${articleId}`);
    },
    reorderArticles: async (companyId: string, updates: { article_id: string; order: number }[]) => {
        const response = await client.put(`/companies/${companyId}/articles/reorder`, updates);
        return response.data;
    },
    getKbTree: async (companyId: string) => {
        const response = await client.get<KBTreeResponse>(`/companies/${companyId}/kb`);
        return response.data;
    },
    createFolder: async (companyId: string, data: Partial<KnowledgeFolder>) => {
        const response = await client.post<KnowledgeFolder>(`/companies/${companyId}/folders`, data);
        return response.data;
    },
    updateFolder: async (companyId: string, folderId: string, data: Partial<KnowledgeFolder>) => {
        const response = await client.put<KnowledgeFolder>(`/companies/${companyId}/folders/${folderId}`, data);
        return response.data;
    },
    deleteFolder: async (companyId: string, folderId: string) => {
        await client.delete(`/companies/${companyId}/folders/${folderId}`);
    },
    reorderKbItems: async (companyId: string, updates: KBItemOrderUpdate[]) => {
        const response = await client.put(`/companies/${companyId}/kb/reorder`, updates);
        return response.data;
    },
    uploadFile: async (file: File) => {
        const formData = new FormData();
        formData.append('file', file);
        const response = await client.post<{ url: string }>('/upload', formData, {
            headers: { 'Content-Type': 'multipart/form-data' }
        });
        return response.data;
    },
    searchArticles: async (query: string, companyId?: string) => {
        const response = await client.get<ArticleSearchResult[]>('/search', { params: { q: query, company_id: companyId } });
        return response.data;
    },
    getArticlePreview: async (articleId: string) => {
        const response = await client.get<{ id: string; title: string; updated_at: string; summary: string }>(`/articles/${articleId}/preview`);
        return response.data;
    },
    getArticleVersions: (companyId: string, articleId: string) =>
        client.get<ArticleVersionList[]>(`/companies/${companyId}/articles/${articleId}/versions`).then(r => r.data),
    getArticleVersion: (companyId: string, articleId: string, versionId: string) =>
        client.get<ArticleVersion>(`/companies/${companyId}/articles/${articleId}/versions/${versionId}`).then(r => r.data),
    restoreArticleVersion: (companyId: string, articleId: string, versionId: string) =>
        client.post<KnowledgeArticle>(`/companies/${companyId}/articles/${articleId}/versions/${versionId}/restore`).then(r => r.data),
    exportArticle: async (companyId: string, articleId: string, format: 'word' | 'pdf', title: string) => {
        const response = await client.get(`/companies/${companyId}/articles/${articleId}/export`, {
            params: { format },
            responseType: 'blob'
        });
        const url = window.URL.createObjectURL(new Blob([response.data]));
        const link = document.createElement('a');
        link.href = url;
        link.setAttribute('download', `${title}.${format === 'word' ? 'docx' : 'pdf'}`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
    },
    /** Import a document as a new article; the backend picks the parser from the file extension. */
    importArticle: async (companyId: string, file: File, folderId?: string | null) => {
        const formData = new FormData();
        formData.append('file', file);
        // Legacy `format` hint: older backends require it; the current one detects the format by extension
        const ext = file.name.split('.').pop()?.toLowerCase() || '';
        const format = ['docx', 'doc', 'odt', 'rtf'].includes(ext) ? 'word'
            : ext === 'pdf' ? 'pdf'
            : ['xlsx', 'xls', 'ods', 'csv'].includes(ext) ? 'excel'
            : 'txt';
        const response = await client.post<KnowledgeArticle>(
            `/companies/${companyId}/articles/import`,
            formData,
            {
                params: folderId ? { format, folder_id: folderId } : { format },
                headers: { 'Content-Type': 'multipart/form-data' },
                timeout: 5 * 60 * 1000,
            }
        );
        return response.data;
    },

    batchExportArticles: async (companyId: string, articleIds: string[], format: 'word' | 'pdf'): Promise<void> => {
        const response = await client.post<Blob>(
            `/companies/${companyId}/articles/batch-export`,
            { article_ids: articleIds, format },
            { responseType: 'blob' }
        );
        const url = window.URL.createObjectURL(new Blob([response.data]));
        const link = document.createElement('a');
        link.href = url;
        link.setAttribute('download', `kb_export_${new Date().getTime()}.zip`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
    },


    // Auth
    login: (username: string, password: string) => {
        const formData = new URLSearchParams();
        formData.append('username', username);
        formData.append('password', password);
        return client.post<LoginResponse>('/auth/token', formData, {
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
        }).then(r => r.data);
    },

    // Two-factor (Duo); the first four run before a session exists
    duoCallback: (state: string, duo_code: string) =>
        client.post<LoginResponse & { enrolled?: boolean }>('/auth/mfa/duo/callback', { state, duo_code }).then(r => r.data),
    duoRetry: (mfa_token: string) =>
        client.post<LoginResponse>('/auth/mfa/duo/retry', { mfa_token }).then(r => r.data),
    mfaEmailSend: (mfa_token: string) =>
        client.post<{ sent_to: string; expires_in: number }>('/auth/mfa/email/send', { mfa_token }).then(r => r.data),
    mfaEmailVerify: (mfa_token: string, code: string) =>
        client.post<LoginResponse>('/auth/mfa/email/verify', { mfa_token, code }).then(r => r.data),
    getMfaStatus: () => client.get<MfaStatus>('/auth/mfa/status').then(r => r.data),
    mfaEnroll: () => client.post<LoginResponse>('/auth/mfa/enroll').then(r => r.data),
    setUserMfa: (userId: string, enabled: boolean) =>
        client.put<{ id: string; mfa_enabled: boolean }>(`/users/${userId}/mfa`, { enabled }).then(r => r.data),
    getDuoSettings: () => client.get<DuoSettings>('/auth/duo/settings').then(r => r.data),
    updateDuoSettings: (data: DuoSettingsUpdate) => client.put<DuoSettings>('/auth/duo/settings', data).then(r => r.data),
    testDuo: () => client.post<{ ok: boolean; message: string }>('/auth/duo/test').then(r => r.data),
    getMe: () => client.get<User>('/auth/me').then(r => r.data),

    // Users (Admin)
    getUsers: () => client.get<User[]>('/users/').then(r => r.data),
    createUser: (data: UserCreate) => client.post<User & MailResult>('/users/', data).then(r => r.data),
    updateUser: (id: string, data: UserUpdate) => client.put<User>(`/users/${id}`, data).then(r => r.data),
    deleteUser: (id: string) => client.delete(`/users/${id}`).then(r => r.data),
    /** Returns a fresh token: every other session of the user ends */
    changePassword: (data: { old_password: string; new_password: string }) =>
        client.post<{ message: string }>('/users/change-password', data).then(r => r.data),
    updateProfile: (data: ProfileIn) => client.put<User>('/users/me', data).then(r => r.data),
    uploadMyPhoto: (file: File) => { const f = new FormData(); f.append('file', file); return client.post<User>('/users/me/photo', f).then(r => r.data); },
    deleteMyPhoto: () => client.delete<User>('/users/me/photo').then(r => r.data),
    /** «חתימה למיילים» (owner 2026-11-28) — only the own one */
    mySignature: () => client.get<MailSignature>('/users/me/signature').then(r => r.data),
    saveMySignature: (data: { text?: string; image_place?: string }) => client.put<MailSignature>('/users/me/signature', data).then(r => r.data),
    uploadSignatureImage: (file: File) => { const f = new FormData(); f.append('file', file); return client.post<MailSignature>('/users/me/signature/image', f).then(r => r.data); },
    deleteSignatureImage: () => client.delete<MailSignature>('/users/me/signature/image').then(r => r.data),
    uploadUserPhoto: (id: string, file: File) => { const f = new FormData(); f.append('file', file); return client.post<User>(`/users/${id}/photo`, f).then(r => r.data); },
    deleteUserPhoto: (id: string) => client.delete<User>(`/users/${id}/photo`).then(r => r.data),
    /** «שכחתי סיסמה» (public): the same answer for anything */
    forgotPassword: (login: string) => client.post<{ ok: boolean; message: string }>('/auth/forgot-password', { login }).then(r => r.data),
    getPasswordHelp: () => client.get<{ recipients: string[]; effective: string[] }>('/system/password-help').then(r => r.data),
    setPasswordHelp: (recipients: string[]) => client.put<{ recipients: string[]; effective: string[] }>('/system/password-help', { recipients }).then(r => r.data),
    resetPassword: (id: string, newPassword: string, sendEmail = true) =>
        client.post<{ ok: boolean } & MailResult>(`/users/${id}/reset-password`, { new_password: newPassword, send_email: sendEmail }).then(r => r.data),
    // E-mails to users (Creator only)
    getMailTemplates: () =>
        client.get<{ templates: MailTemplate[]; placeholders: string[]; portal_url: string; max_attachment: number }>('/mail-templates').then(r => r.data),
    saveMailTemplate: (key: string, subject: string, body: string) =>
        client.put<MailTemplate>(`/mail-templates/${key}`, { subject, body }).then(r => r.data),
    uploadMailTemplateAttachment: (key: string, file: File) => {
        const form = new FormData();
        form.append('file', file);
        return client.post<MailTemplate>(`/mail-templates/${key}/attachment`, form).then(r => r.data);
    },
    deleteMailTemplateAttachment: (key: string) => client.delete<MailTemplate>(`/mail-templates/${key}/attachment`).then(r => r.data),
    testMailTemplate: (key: string) => client.post<{ sent: boolean; to: string }>(`/mail-templates/${key}/test`).then(r => r.data),
    logoutUserEverywhere: (id: string) => client.post(`/users/${id}/logout-all`).then(r => r.data),
    logout: () => client.post('/auth/logout').then(r => r.data),
    logoutEverywhere: () => client.post('/auth/logout-all').then(r => r.data),

    // Module switches
    getModules: () => client.get<ModuleSettings>('/system/modules').then(r => r.data),
    updateModules: (data: ModuleSettings) => client.put<ModuleSettings>('/system/modules', data).then(r => r.data),
    priorityConnection: () => client.get<PriorityConnection>('/priority-connection').then(r => r.data),
    priorityUsage: () => client.get<{ days: PriorityUsageDay[] }>('/priority-connection/usage').then(r => r.data),
    savePriorityConnection: (body: { base_url: string; api_user: string; api_pass: string; is_mock_mode: boolean }) =>
        client.put<PriorityConnection>('/priority-connection', body).then(r => r.data),
    testPriorityConnection: (body: { base_url: string; api_user: string; api_pass: string }) =>
        client.post<{ ok: boolean; message: string; details: string[] }>('/priority-connection/test', body).then(r => r.data),
    securityStatus: () => client.get<{ modules: Record<string, ModuleStatus> }>('/system/security/status').then(r => r.data),
    // the bell next to the profile (backend services/notifications.py)
    notifications: () => client.get<{ items: AppNotification[] }>('/notifications').then(r => r.data),
    // «ניהול» → «אבחון מערכת» (backend routers/diagnostics.py)
    diagnostics: (refresh = false) => client.get<DiagSummary>('/system/diagnostics', { params: refresh ? { refresh: true } : {} }).then(r => r.data),
    diagnosticsFull: () => client.post<DiagFull>('/system/diagnostics/full', undefined, { timeout: 120000 }).then(r => r.data),
    modulesStatus: () => client.get<{ modules: Record<string, ModuleStatus>; switches: ModuleSettings }>('/system/modules/status').then(r => r.data),
    toggleModule: (key: string, enabled: boolean) => client.patch<ModuleSettings>(`/system/modules/${key}`, { enabled }).then(r => r.data),

    // Microsoft 365 of the customers (routers/m365.py) — read-only in Microsoft 365
    m365Settings: () => client.get<M365Settings>('/m365/settings').then(r => r.data),
    m365SaveSettings: (body: Record<string, unknown>) => client.put<M365Settings>('/m365/settings', body).then(r => r.data),
    m365Requests: (tenant?: string) => client.get<M365Request[]>('/m365/requests', { params: tenant ? { tenant } : {} }).then(r => r.data),
    m365ConnectStart: (companyId: string) => client.post<{ url: string; redirect_uri: string }>('/m365/connect/start', { company_id: companyId }).then(r => r.data),
    m365ConnectFinish: (body: Record<string, string | null>) =>
        client.post<{ company_id: string; company: string; tenant: M365Tenant; sync_queued: boolean; refreshed?: boolean; added?: string[] }>('/m365/connect/finish', body).then(r => r.data),
    m365ConnectOwn: (body: { company_id: string; tenant_id: string; client_id: string; client_secret: string }) =>
        client.post<{ tenant: M365Tenant; sync_queued: boolean }>('/m365/connect/own', body).then(r => r.data),
    m365ConnectDemo: (companyId: string) => client.post<{ tenant: M365Tenant }>('/m365/connect/demo', { company_id: companyId }).then(r => r.data),
    m365Tenants: () => client.get<M365CompanyRow[]>('/m365/tenants').then(r => r.data),
    m365ByCompany: (companyId: string) => client.get<M365CompanyRow>(`/m365/tenants/by-company/${companyId}`).then(r => r.data),
    m365Runs: (tid: number) => client.get<M365SyncRun[]>(`/m365/tenants/${tid}/runs`).then(r => r.data),
    m365Sync: (tid: number) => client.post<{ queued: boolean; status?: string }>(`/m365/tenants/${tid}/sync`).then(r => r.data),
    m365TenantOptions: (tid: number, body: { auto_sync: boolean; import_unlicensed?: boolean | null; allowed_countries?: string[] | null }) =>
        client.put<M365Tenant>(`/m365/tenants/${tid}/options`, body).then(r => r.data),
    m365TenantLabel: (tid: number, label: string | null) => client.put<M365Tenant>(`/m365/tenants/${tid}/label`, { label }).then(r => r.data),
    m365Disconnect: (tid: number) => client.delete(`/m365/tenants/${tid}`).then(r => r.data),
    m365Overview: () => client.get<M365Overview>('/m365/overview').then(r => r.data),
    m365Users: (tenant?: number) => client.get<M365UserRow[]>('/m365/users', { params: tenant ? { tenant } : {} }).then(r => r.data),
    m365Licenses: (tenant?: number) => client.get<M365Sku[]>('/m365/licenses', { params: tenant ? { tenant } : {} }).then(r => r.data),
    m365Security: (tenant?: number) => client.get<M365SecurityRow[]>('/m365/security', { params: tenant ? { tenant } : {} }).then(r => r.data),
    m365Reports: () => client.get<M365ReportMeta[]>('/m365/reports').then(r => r.data),
    m365Report: (key: string, tenant?: number) => client.get<M365Report>(`/m365/reports/${key}`, { params: tenant ? { tenant } : {} }).then(r => r.data),
    m365ReportExport: async (key: string, fmt: 'xlsx' | 'csv', title: string, tenant?: number) => {
        const r = await client.get(`/m365/reports/${key}/export`, { params: { fmt, ...(tenant ? { tenant } : {}) }, responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = `${title}.${fmt}`;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    /** «ייצוא» of «משתמשים» — the rows on the screen (owner 2026-11-26) */
    m365UsersExport: async (ids: number[], fmt: 'xlsx' | 'csv', tenant?: number) => {
        const r = await client.post('/m365/users/export', { ids }, { params: { fmt, ...(tenant ? { tenant } : {}) }, responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = `משתמשי Microsoft 365 - ${new Date().toISOString().slice(0, 10)}.${fmt}`;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    m365Insights: (tenant: number) => client.get<M365Insight>('/m365/insights', { params: { tenant } }).then(r => r.data),
    m365InsightsAll: () => client.get<M365Insight[]>('/m365/insights').then(r => r.data),
    m365Events: (params: { tenant?: number; days?: number; kind?: string; severity?: string }) => client.get<M365Event[]>('/m365/events', { params }).then(r => r.data),
    m365Devices: (tenant?: number) => client.get<M365Device[]>('/m365/devices', { params: tenant ? { tenant } : {} }).then(r => r.data),
    m365Alerts: () => client.get<M365AlertsPage>('/m365/alerts').then(r => r.data),
    m365AlertCreate: (rule: M365AlertRule) => client.post<M365AlertRule>('/m365/alerts/rules', rule).then(r => r.data),
    m365AlertUpdate: (id: number, rule: M365AlertRule) => client.put<M365AlertRule>(`/m365/alerts/rules/${id}`, rule).then(r => r.data),
    m365AlertDelete: (id: number) => client.delete(`/m365/alerts/rules/${id}`).then(r => r.data),
    m365AlertPreview: (rule: M365AlertRule) => client.post<M365AlertPreview>('/m365/alerts/preview', rule, { params: rule.id ? { rule_id: rule.id } : {} }).then(r => r.data),
    m365AlertSettings: (body: M365AlertsPage['settings']) => client.put<M365AlertsPage['settings']>('/m365/alerts/settings', body).then(r => r.data),
    m365AlertTest: (id: number) => client.post<{ status: string; error: string | null; recipients: string[]; items: number }>(`/m365/alerts/rules/${id}/test`).then(r => r.data),

    // «דף הבית» of a company (routers/portfolio_home.py)
    portfolioHome: (companyId: string) => client.get<HomePage>(`/portfolio-home/${companyId}`).then(r => r.data),
    savePortfolioHome: (companyId: string, data: HomeData) => client.put<{ data: HomeData }>(`/portfolio-home/${companyId}`, { data }).then(r => r.data),
    portfolioHomeAutofill: (companyId: string) => client.post<AutofillResult>(`/portfolio-home/${companyId}/autofill`).then(r => r.data),
    portfolioHomeTemplate: () => client.get<{ id: number | null; name: string; template: HomeData }>('/portfolio-home/template').then(r => r.data),
    homeTemplates: () => client.get<HomeTemplate[]>('/portfolio-home/templates').then(r => r.data),
    createHomeTemplate: (body: { name: string; data?: HomeData; is_default?: boolean }) => client.post<HomeTemplate>('/portfolio-home/templates', body).then(r => r.data),
    updateHomeTemplate: (id: number, body: { name?: string; data?: HomeData; is_default?: boolean }) =>
        client.put<HomeTemplate>(`/portfolio-home/templates/${id}`, body).then(r => r.data),
    deleteHomeTemplate: (id: number) => client.delete(`/portfolio-home/templates/${id}`).then(r => r.data),
    applyHomeTemplate: (companyId: string, templateId: number, includeChildren: boolean) =>
        client.post<ApplyResult>(`/portfolio-home/${companyId}/apply-template`, { template_id: templateId, include_children: includeChildren }).then(r => r.data),

    // Company Notes
    getNotes: (companyId: string) =>
        client.get<CompanyNote[]>(`/companies/${companyId}/notes`).then(r => r.data),

    createNote: (companyId: string, data: NoteCreate) =>
        client.post<CompanyNote>(`/companies/${companyId}/notes`, data).then(r => r.data),

    updateNote: (companyId: string, noteId: string, data: NoteUpdate) =>
        client.patch<CompanyNote>(`/companies/${companyId}/notes/${noteId}`, data).then(r => r.data),

    deleteNote: (companyId: string, noteId: string) =>
        client.delete(`/companies/${companyId}/notes/${noteId}`).then(r => r.data),

    // Article Attachments
    uploadAttachment: (articleId: string, file: File) => {
        const formData = new FormData();
        formData.append('file', file);
        return client.post<ArticleAttachment>(`/articles/${articleId}/attachments`, formData, {
            headers: { 'Content-Type': 'multipart/form-data' }
        }).then(r => r.data);
    },

    getAttachments: (articleId: string) =>
        client.get<ArticleAttachment[]>(`/articles/${articleId}/attachments`).then(r => r.data),

    downloadAttachment: (attachmentId: string) =>
        client.get(`/attachments/${attachmentId}/download`, {
            responseType: 'blob'
        }).then(r => r.data),

    deleteAttachment: (attachmentId: string) =>
        client.delete(`/attachments/${attachmentId}`).then(r => r.data),

    // Domains (backend/app/routers/domains.py)
    getDomains: () =>
        client.get<Domain[]>('/domains').then(r => r.data),
    getDomainsOverview: () => client.get<DomainsOverview>('/domains/overview').then(r => r.data),
    setDomainCompany: (id: string, company_id: string | null, dismiss = false) =>
        client.put<Domain>(`/domains/${id}/company`, { company_id, dismiss }).then(r => r.data),
    acceptDomainSuggestions: (data: { ids?: string[]; confidence?: 'high' | 'medium' | 'low' }) =>
        client.post<{ linked: number }>('/domains/company-suggestions/accept', { ids: data.ids || [], confidence: data.confidence || null }).then(r => r.data),
    refreshDomainSuggestions: () => client.post<{ suggested: number }>('/domains/company-suggestions/refresh').then(r => r.data),
    getCompanyDomains: (companyId: string) => client.get<Domain[]>(`/domains/by-company/${companyId}`).then(r => r.data),
    sendDomainDigest: () => client.post<{ sent: boolean; items: number; to: string[] }>('/domain-settings/digest/send').then(r => r.data),

    createDomains: (urls: string[]) =>
        client.post<DomainCreateResult>('/domains', { urls }).then(r => r.data),

    getDomain: (domainId: string) =>
        client.get<Domain>(`/domains/${domainId}`).then(r => r.data),

    deleteDomain: (domainId: string) =>
        client.delete(`/domains/${domainId}`).then(r => r.data),

    updateDomain: (domainId: string, data: { url: string }) =>
        client.put<Domain>(`/domains/${domainId}`, data).then(r => r.data),

    checkDomain: (domainId: string) =>
        client.post<Domain>(`/domains/${domainId}/check`).then(r => r.data),

    scanDomain: (domainId: string) =>
        client.post<Domain>(`/domains/${domainId}/scan`).then(r => r.data),

    scanAllDomains: () =>
        client.post('/domains/scan-all').then(r => r.data),

    // «מקובל» / «שינוי רמה» / «לא לשלוח במייל» (mode 'none' = back to the scanner's own judgement)
    setFindingOverride: (domainId: string, fp: string, body: { mode: 'accepted' | 'level' | 'mute' | 'none'; level?: string | null; note?: string | null; until?: string | null }) =>
        client.put<Domain>(`/domains/${domainId}/findings/${fp}`, body).then(r => r.data),
    // «ביטול התראה»: ssl_expiry / domain_expiry (until a renewal) or a record's changes (chg:…)
    setDomainMailMute: (domainId: string, key: string, on: boolean, note?: string | null) =>
        client.put<Domain>(`/domains/${domainId}/mail-mutes`, { key, on, note }).then(r => r.data),

    getDomainReport: (domainId: string) =>
        client.get<ScanDetail | null>(`/domains/${domainId}/report`).then(r => r.data),

    getDomainScans: (domainId: string) =>
        client.get<ScanSummary[]>(`/domains/${domainId}/scans`).then(r => r.data),

    getDomainScan: (domainId: string, scanId: string) =>
        client.get<ScanDetail>(`/domains/${domainId}/scans/${scanId}`).then(r => r.data),

    getDomainChanges: (domainId: string) =>
        client.get<DomainChange[]>(`/domains/${domainId}/changes`).then(r => r.data),

    getRecentDomainChanges: (days = 7) =>
        client.get<DomainChange[]>('/domains/changes/recent', { params: { days } }).then(r => r.data),

    getDomainNotifications: (domainId: string) =>
        client.get<NotificationLog[]>(`/domains/${domainId}/notifications`).then(r => r.data),

    notifyDomain: (domainId: string) =>
        client.post(`/domains/${domainId}/notify`).then(r => r.data),

    importDomainsFromExcel: (file: File) => {
        const formData = new FormData();
        formData.append('file', file);
        return client.post<{ message: string; count: number; skipped: SkippedDomain[] }>('/domains/import', formData, {
            headers: { 'Content-Type': 'multipart/form-data' }
        }).then(r => r.data);
    },

    /** Excel with everything (list, findings, registration, DNS, mail, SSL, NS, IPs, changes); one domain if id given */
    exportDomainsExcel: async (domainId?: string, name = 'domains') => {
        const response = await client.get(domainId ? `/domains/${domainId}/export.xlsx` : '/domains/export.xlsx', { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([response.data]));
        const link = document.createElement('a');
        link.href = url;
        link.setAttribute('download', `${name}_${new Date().toISOString().slice(0, 10)}.xlsx`);
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
    },

    // Feedback reports (red-panda button; list/handling: Creator only)
    sendFeedback: (data: FeedbackCreate, files: { blob: Blob; name: string }[]) => {
        const form = new FormData();
        form.append('data', JSON.stringify(data));
        files.forEach(f => form.append('files', f.blob, f.name));
        return client.post<FeedbackReport>('/feedback', form).then(r => r.data);
    },
    getFeedbackReports: (status?: string) =>
        client.get<FeedbackReport[]>('/feedback', { params: status ? { status } : {} }).then(r => r.data),
    getFeedbackReport: (number: number) =>
        client.get<FeedbackReport>(`/feedback/${number}`).then(r => r.data),
    updateFeedbackReport: (number: number, data: { status?: string; admin_note?: string }) =>
        client.patch<FeedbackReport>(`/feedback/${number}`, data).then(r => r.data),
    notifyFeedbackReporter: (number: number, message: string, status?: string) =>
        client.post<FeedbackReport>(`/feedback/${number}/notify-reporter`, { message, status }).then(r => r.data),
    /** the same e-mail with files attached (owner 2026-12-04) — never stored, only mailed */
    notifyFeedbackReporterFiles: (number: number, message: string, files: File[], status?: string) => {
        const fd = new FormData();
        fd.append('message', message);
        if (status) fd.append('status', status);
        files.forEach(f => fd.append('files', f));
        return client.post<FeedbackReport>(`/feedback/${number}/notify-reporter-files`, fd).then(r => r.data);
    },
    resendFeedbackEmail: (number: number) =>
        client.post<FeedbackReport>(`/feedback/${number}/resend`).then(r => r.data),
    deleteFeedbackReport: (number: number) =>
        client.delete(`/feedback/${number}`).then(r => r.data),
    getFeedbackAttachment: (id: string) =>
        client.get<Blob>(`/feedback/attachments/${id}`, { responseType: 'blob' }).then(r => r.data),
    getFeedbackSettings: () =>
        client.get<FeedbackSettings>('/feedback/settings').then(r => r.data),
    updateFeedbackSettings: (recipients: string) =>
        client.put<FeedbackSettings>('/feedback/settings', { recipients }).then(r => r.data),

    // SSL of the portal's own site (Creator only)
    getTlsStatus: () => client.get<TlsStatus>('/tls/status').then(r => r.data),
    getTlsCertificates: () => client.get<TlsCertificate[]>('/tls/certificates').then(r => r.data),
    getTlsEvents: () => client.get<TlsEvent[]>('/tls/events').then(r => r.data),
    uploadTlsCertificate: (form: FormData) => client.post<TlsCertificate>('/tls/certificates/upload', form).then(r => r.data),
    createSelfSignedTls: (data: { name?: string; domains: string[]; days: number }) =>
        client.post<TlsCertificate>('/tls/certificates/self-signed', data).then(r => r.data),
    requestLetsEncrypt: (data: LetsEncryptRequest) => client.post<TlsCertificate>('/tls/certificates/letsencrypt', data).then(r => r.data),
    renewTlsCertificate: (id: string) => client.post<TlsCertificate>(`/tls/certificates/${id}/renew`).then(r => r.data),
    setTlsAutoRenew: (id: string, enabled: boolean) =>
        client.post<TlsCertificate>(`/tls/certificates/${id}/auto-renew`, null, { params: { enabled } }).then(r => r.data),
    deleteTlsCertificate: (id: string) => client.delete(`/tls/certificates/${id}`).then(r => r.data),
    downloadTlsCertificate: async (id: string, name: string) => {
        const r = await client.get(`/tls/certificates/${id}/download`, { responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = `${name.replace(/\*/g, 'wildcard')}.pem`;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    applyTlsSettings: (data: { https: boolean; redirect: boolean; hsts: boolean; server_names: string[]; active_cert_id: string | null; https_port: number }) =>
        client.put<{ ok: boolean; pending_confirm: boolean; confirm_seconds: number | null }>('/tls/settings', data).then(r => r.data),
    confirmTls: () => client.post<{ ok: boolean; pending: boolean }>('/tls/confirm').then(r => r.data),
    testHttp01: (domain: string) => client.post<{ ok: boolean; message: string }>('/tls/http01-test', { domain }).then(r => r.data),

    // Mail2Priority (IMAP → Priority service calls)
    // Remote access through Cloudflare Tunnel + Access (routers/remote_access.py, routers/auth.py sso_*)
    ssoStatus: () => client.get<SsoStatus>('/auth/sso/status').then(r => r.data),
    ssoLogin: () => client.post<LoginResponse>('/auth/sso/cloudflare').then(r => r.data),
    raGetSettings: () => client.get<RemoteAccessOut>('/remote-access/settings').then(r => r.data),
    raSaveSettings: (data: RemoteAccessSettings) => client.put<RemoteAccessOut & { nginx_applied: boolean | null }>('/remote-access/settings', data).then(r => r.data),
    raTestJwks: (team_domain: string) => client.post<{ ok: boolean; message: string; details: string[] }>('/remote-access/test/jwks', { team_domain }).then(r => r.data),
    raTestMe: () => client.get<RemoteAccessMe>('/remote-access/test/me').then(r => r.data),
    raTestCloudflared: () => client.get<{ ok: boolean; message: string; details: string[] }>('/remote-access/test/cloudflared').then(r => r.data),
    releaseMail: () => client.get<ReleaseMailOut>('/system/release-mail').then(r => r.data),
    saveReleaseMail: (data: { enabled: boolean; recipients: string }) => client.put<ReleaseMailOut>('/system/release-mail', data).then(r => r.data),
    releaseMailPreview: (version: string) => client.get<string>(`/system/release-mail/preview/${version}`, { responseType: 'text' }).then(r => r.data),
    sendReleaseMail: (version: string, to?: string[]) => client.post<ReleaseMailOut & { to: string[] }>('/system/release-mail/send', { version, to: to || null }, { timeout: 90000 }).then(r => r.data),
    raLogins: () => client.get<RemoteLogin[]>('/remote-access/logins').then(r => r.data),
    raWizMode: (mode: string) => client.put<{ settings: RemoteAccessSettings }>('/remote-access/wizard/mode', { mode }).then(r => r.data),
    raWizConnect: (token?: string, account_id?: string) => client.post<RaConnect>('/remote-access/wizard/connect', { token: token || null, account_id: account_id || null }).then(r => r.data),
    raWizForgetToken: () => client.delete('/remote-access/wizard/token').then(r => r.data),
    raWizCheck: (data: { account_id: string; zone_id?: string; host?: string }) => client.post<RaCheck>('/remote-access/wizard/check', data).then(r => r.data),
    raWizApply: (data: { account_id: string; zone_id: string; host: string; idps: string[]; emails: string[]; domains: string[]; replace_dns: boolean }) =>
        client.post<{ ok: boolean; steps: RaStep[]; settings: RemoteAccessSettings; command: string | null }>('/remote-access/wizard/apply', data, { timeout: 120000 }).then(r => r.data),
    raWizConnector: () => client.get<{ command: string; tunnel: { status: string; connections: number; colos: string[] }; local: { ok: boolean; message: string; details: string[] }; connected: boolean }>('/remote-access/wizard/connector').then(r => r.data),
    raEditorPath: () => client.get<RaEditorPath>('/remote-access/editor-path', { timeout: 30000 }).then(r => r.data),
    raEditorPathFix: (body: { token?: string; account_id?: string }) =>
        client.post<{ ok: boolean; account_id: string; host: string; check: RaEditorPath['check'] }>('/remote-access/editor-path', body, { timeout: 60000 }).then(r => r.data),
    raEditorStuck: () => client.post<{ queued: boolean }>('/remote-access/editor-path/stuck').then(r => r.data),
    raWizEditorPath: () => client.post<{ ok: boolean; settings: RemoteAccessSettings }>('/remote-access/wizard/editor-path', {}, { timeout: 60000 }).then(r => r.data),
    raWizProbe: () => client.post<{ checks: RaCheckItem[] }>('/remote-access/wizard/probe', {}, { timeout: 90000 }).then(r => r.data),
    raWizMigrate: () => client.get<RaMigrate>('/remote-access/wizard/migrate').then(r => r.data),
    raWizPortalUrl: () => client.post<{ portal_url: string; previous: string | null }>('/remote-access/wizard/portal-url').then(r => r.data),
    raWizMeta: () => client.get<{ bots: RaMetaBot[] }>('/remote-access/wizard/meta').then(r => r.data),
    raWizMetaMove: () => client.post<{ results: RaCheckItem[] }>('/remote-access/wizard/meta').then(r => r.data),
    raWizLock: (lock: boolean, allow: string[]) => client.put<{ settings: RemoteAccessSettings }>('/remote-access/wizard/lock', { lock, allow }).then(r => r.data),
    raWizRemove: () => client.post<{ removed: { label: string; ok: boolean; message?: string }[]; portal_url: string | null }>('/remote-access/wizard/remove', {}, { timeout: 120000 }).then(r => r.data),

    // Acronis billing (routers/acronis_billing.py, docs/acronis/BILLING.md)
    acrBillStatus: () => client.get<AcrBillingStatus>('/acronis/billing/status').then(r => r.data),
    acrBillAvailable: (from: string, to: string, level: string) => client.get<AcrUsageAvailable>('/acronis/billing/available', { params: { from, to, level } }).then(r => r.data),
    acrBillReport: (config: AcrUsageConfig) => client.post<AcrUsageReport>('/acronis/billing/report', { config }).then(r => r.data),
    acrBillExport: async (config: AcrUsageConfig, fmt: 'xlsx' | 'csv', title: string) => {
        const r = await client.post('/acronis/billing/report/export', { config, title }, { params: { fmt }, responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = `${title} ${config.from}_${config.to}.${fmt}`;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    acrBillViews: () => client.get<{ id: number; name: string; config: AcrUsageConfig; created_by: string | null }[]>('/acronis/billing/views').then(r => r.data),
    acrBillViewSave: (name: string, config: AcrUsageConfig, id?: number) =>
        (id ? client.put(`/acronis/billing/views/${id}`, { name, config }) : client.post('/acronis/billing/views', { name, config })).then(r => r.data),
    acrBillViewDelete: (id: number) => client.delete(`/acronis/billing/views/${id}`).then(r => r.data),
    acrBillImport: (file: File) => {
        const form = new FormData();
        form.append('file', file);
        return client.post<{ id: number; kind: string; account: string | null; period_day: string | null; rows: number }>('/acronis/billing/import', form).then(r => r.data);
    },
    acrBillImports: () => client.get<{ api: { first: string | null; last: string | null; days: number }; imports: AcrBillingImport[] }>('/acronis/billing/imports').then(r => r.data),
    acrBillImportDelete: (id: number) => client.delete(`/acronis/billing/imports/${id}`).then(r => r.data),
    acrBillFetch: (months: string[], connections: number[], refresh: boolean) =>
        client.post<{ queued: number }>('/acronis/billing/fetch', { months, connections, refresh }).then(r => r.data),
    acrBillAutoList: () => client.get<AcrAutoFetch[]>('/acronis/billing/auto').then(r => r.data),
    acrBillAutoSet: (id: number, enabled: boolean, shift_saturday: boolean, mode: 'prev_month' | 'month_end') => client.put(`/acronis/billing/auto/${id}`, { enabled, shift_saturday, mode }).then(r => r.data),
    acrBillFetches: () => client.get<AcrRemoteReportRow[]>('/acronis/billing/fetches').then(r => r.data),
    acrBillSkus: () => client.get<AcrSkuRow[]>('/acronis/billing/skus').then(r => r.data),
    acrBillSkuNote: (sku: string, note: string) => client.put(`/acronis/billing/skus/${encodeURIComponent(sku)}`, { note }).then(r => r.data),
    acrBillInvoice: (id: number) => client.get<AcrInvoiceView>(`/acronis/billing/invoice/${id}`).then(r => r.data),
    // finance (permission acronis.finance)
    acrFinPrices: () => client.get<AcrPriceTable>('/acronis/finance/prices').then(r => r.data),
    acrFinPriceUpload: (kind: 'cost' | 'sale', file: File, month: string | null, preview: boolean) => {
        const form = new FormData();
        form.append('kind', kind);
        if (month) form.append('month', month);
        form.append('file', file);
        return client.post<AcrPricePreview & { rows: number }>(`/acronis/finance/prices/${preview ? 'preview' : 'import'}`, form).then(r => r.data);
    },
    acrFinSalePrice: (sku: string, sale_price: number | null) => client.put(`/acronis/finance/prices/${encodeURIComponent(sku)}`, { sale_price }).then(r => r.data),
    acrFinVersionDelete: (id: number) => client.delete(`/acronis/finance/prices/versions/${id}`).then(r => r.data),
    acrFinSettings: (body: Partial<AcrFinanceSettings>) => client.put<AcrFinanceSettings>('/acronis/finance/settings', body).then(r => r.data),
    acrFinMonths: () => client.get<string[]>('/acronis/finance/months').then(r => r.data),
    acrFinOverview: (month: string) => client.get<AcrFinOverview>('/acronis/finance/overview', { params: { month } }).then(r => r.data),
    acrFinCustomer: (month: string, name: string) => client.get<AcrFinDetail>('/acronis/finance/customer', { params: { month, name } }).then(r => r.data),
    acrTariffs: () => client.get<{ tariffs: AcrTariff[]; defaults: AcrTariffSettings }>('/acronis/billing/tariffs').then(r => r.data),
    acrTariffSave: (body: { name: string; settings: AcrTariffSettings; is_default: boolean }, id?: number) =>
        (id ? client.put<AcrTariff>(`/acronis/billing/tariffs/${id}`, body) : client.post<AcrTariff>('/acronis/billing/tariffs', body)).then(r => r.data),
    acrTariffDelete: (id: number) => client.delete(`/acronis/billing/tariffs/${id}`).then(r => r.data),
    acrPlans: (from: string, to: string) => client.get<AcrPlanRow[]>('/acronis/billing/plans', { params: { from, to } }).then(r => r.data),
    acrPlanSave: (body: { tenant_path: string; tenant_name: string; tariff_id: number | null; custom: AcrTariffSettings | null; enabled: boolean; bill_to: string | null; notes: string | null }) =>
        client.put('/acronis/billing/plans', body).then(r => r.data),
    acrPlanDelete: (id: number) => client.delete(`/acronis/billing/plans/${id}`).then(r => r.data),
    acrInvPreview: (from: string, to: string, tenants: string[] = [], settings?: AcrTariffSettings) =>
        client.post<AcrInvoiceRow[]>('/acronis/billing/invoices/preview', { from, to, tenants, settings }).then(r => r.data),
    acrInvCreate: (from: string, to: string, tenants: string[], replace: boolean) =>
        client.post<{ made: number; kept: number }>('/acronis/billing/invoices', { from, to, tenants, replace }).then(r => r.data),
    acrInvoices: (from?: string, to?: string) => client.get<AcrInvoiceRow[]>('/acronis/billing/invoices', { params: from && to ? { from, to } : {} }).then(r => r.data),
    acrInvSave: (id: number, body: Partial<{ status: string; notes: string; bill_to: string; lines: unknown[]; fixed: unknown[]; settings: Partial<AcrTariffSettings> }>) =>
        client.put<AcrInvoiceRow>(`/acronis/billing/invoices/${id}`, body).then(r => r.data),
    acrInvDelete: (id: number) => client.delete(`/acronis/billing/invoices/${id}`).then(r => r.data),
    acrInvExport: async (ids: number[], fmt: 'xlsx' | 'csv', name: string) => {
        const r = await client.get('/acronis/billing/invoices/export', { params: { ids: ids.join(','), fmt }, responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data]));
        const a = document.createElement('a');
        a.href = url;
        a.download = `${name}.${fmt}`;
        a.click();
        window.URL.revokeObjectURL(url);
    },

    // Acronis Cyber Protect — read-only (routers/acronis.py, docs/acronis/)
    acrGetSettings: () => client.get<AcrSettings>('/acronis/settings').then(r => r.data),
    acrConnections: () => client.get<AcrConnection[]>('/acronis/connections').then(r => r.data),
    acrConnCreate: (data: AcrSettingsIn) => client.post<AcrSettings>('/acronis/connections', data).then(r => r.data),
    acrConnSave: (id: number, data: AcrSettingsIn) => client.put<AcrSettings>(`/acronis/connections/${id}`, data).then(r => r.data),
    acrConnDelete: (id: number) => client.delete(`/acronis/connections/${id}`).then(r => r.data),
    acrConnTest: (id: number, settings?: AcrSettingsIn) =>
        client.post<{ ok: boolean; message: string; details: string[]; tenant?: { id: string; name: string; kind: string } }>(`/acronis/connections/${id}/test`, { settings }).then(r => r.data),
    acrTenants: (parent_id?: string, connection?: number) =>
        client.get<{ parent_id: string; items: AcrTenant[] }>('/acronis/tenants', { params: { ...(parent_id ? { parent_id } : {}), ...(connection ? { connection } : {}) } }).then(r => r.data),
    acrExplore: (path: string, tenant_scope?: string, connection?: number) =>
        client.get<{ ok: boolean; data: unknown; status?: number; error?: string }>('/acronis/explorer', { params: { path, ...(tenant_scope ? { tenant_scope } : {}), ...(connection ? { connection } : {}) } }).then(r => r.data),
    acrRequests: () => client.get<AcrRequest[]>('/acronis/requests').then(r => r.data),
    acrSyncStatus: () => client.get<{ running: boolean; runs: AcrSyncRun[] }>('/acronis/sync/status').then(r => r.data),
    acrSyncNow: () => client.post('/acronis/sync').then(r => r.data),
    acrSyncOptions: (o: { sync_minutes: number; alerts_minutes: number; stale_days: number }) => client.put('/acronis/sync/options', o).then(r => r.data),
    acrOverview: () => client.get<AcrOverview>('/acronis/overview').then(r => r.data),
    acrCustomers: () => client.get<AcrCustomerRow[]>('/acronis/customers').then(r => r.data),
    acrCustomer: (uid: string) => client.get<AcrCustomer>(`/acronis/customers/${uid}`).then(r => r.data),
    acrDevices: (params: { customer?: string; status?: string; kind?: string; q?: string }) => client.get<AcrDeviceShort[]>('/acronis/devices', { params }).then(r => r.data),
    acrDevice: (id: string) => client.get<AcrDeviceFull>(`/acronis/devices/${id}`).then(r => r.data),
    acrRecoveryPoints: (id: string) => client.get<AcrRecoveryPoint[]>(`/acronis/devices/${id}/recovery-points`).then(r => r.data),
    acrArchives: (customer?: string) => client.get<AcrArchive[]>('/acronis/archives', { params: customer ? { customer } : {} }).then(r => r.data),
    acrAlerts: (params: { customer?: string; severity?: string; category?: string; q?: string; days?: number; limit?: number }) =>
        client.get<{ items: AcrAlert[]; severity: Record<string, number>; category: Record<string, number> }>('/acronis/alerts', { params }).then(r => r.data),
    acrAlert: (id: string) => client.get<AcrAlert>(`/acronis/alerts/${id}`).then(r => r.data),
    acrReportCatalog: () => client.get<{ columns: Record<string, AcrReportColumn[]>; defaults: Record<string, string[]>; statuses: Record<string, string>; storage_types: Record<string, string> }>('/acronis/reports/catalog').then(r => r.data),
    acrReportRun: (config: AcrReportConfig) => client.post<AcrReport>('/acronis/reports/run', { config }).then(r => r.data),
    acrReportExport: async (config: AcrReportConfig, fmt: 'xlsx' | 'csv', title: string) => {
        const r = await client.post(`/acronis/reports/export?fmt=${fmt}`, { config, title }, { responseType: 'blob' });
        const url = URL.createObjectURL(r.data);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${title}.${fmt}`;
        a.click();
        URL.revokeObjectURL(url);
    },
    acrTemplates: () => client.get<{ id: number; name: string; config: AcrReportConfig; created_by: string | null; updated_at: string | null; schedule: AcrSchedule | null; next_run: string | null }[]>('/acronis/reports/templates').then(r => r.data),
    acrTemplateSave: (name: string, config: AcrReportConfig, id?: number) =>
        (id ? client.put(`/acronis/reports/templates/${id}`, { name, config }) : client.post('/acronis/reports/templates', { name, config })).then(r => r.data),
    acrTemplateDelete: (id: number) => client.delete(`/acronis/reports/templates/${id}`).then(r => r.data),
    acrTemplateSchedule: (id: number, schedule: AcrSchedule) => client.put(`/acronis/reports/templates/${id}/schedule`, schedule).then(r => r.data),
    acrTemplateSend: (id: number, to?: string) => client.post<{ ok: boolean; to: string[] }>(`/acronis/reports/templates/${id}/send`, { to: to || null }).then(r => r.data),
    acrTrends: (customer?: string, days = 30) =>
        client.get<{ status: { day: string; devices: number; ok: number; warning: number; error: number; critical: number; no_plan: number; stale: number; offline: number; storage: number; backups: number }[];
                     alerts: { day: string; critical: number; warning: number; information: number }[] }>('/acronis/trends', { params: { days, ...(customer ? { customer } : {}) } }).then(r => r.data),
    acrLinks: () => client.get<{ company_id: string; company: string; tenant_uuid: string; tenant: string | null; linked_by: string | null }[]>('/acronis/links').then(r => r.data),
    acrUnlink: (company_id: string, tenant_uuid: string) => client.delete(`/acronis/links/${company_id}/${tenant_uuid}`).then(r => r.data),
    acrSetLink: (company_id: string, tenant_uuid: string | null) => client.put('/acronis/links', { company_id, tenant_uuid }).then(r => r.data),
    acrLinkOfCompany: (company_id: string) => client.get<{ linked: boolean; tenant_uuid?: string; tenant?: string | null; tenants?: { tenant_uuid: string; tenant: string | null }[] }>(`/acronis/links/company/${company_id}`).then(r => r.data),

    // WhatsApp → Priority (routers/whatsapp.py)
    waGetSettings: () => client.get<WaSettings>('/whatsapp/settings').then(r => r.data),
    waSaveSettings: (data: WaSettingsIn) => client.put<WaSettings>('/whatsapp/settings', data).then(r => r.data),
    waClearSecret: (field: string) => client.post<WaSettings>('/whatsapp/settings/clear-secret', { field }).then(r => r.data),
    waRotateWebhook: () => client.post<WaSettings>('/whatsapp/settings/webhook-token').then(r => r.data),
    waUploadLogo: (file: File) => {
        const form = new FormData();
        form.append('file', file);
        return client.post<WaSettings>('/whatsapp/settings/logo', form).then(r => r.data);
    },
    waDeleteLogo: () => client.delete<WaSettings>('/whatsapp/settings/logo').then(r => r.data),
    waLogoUrl: async () => {
        const r = await client.get('/whatsapp/settings/logo', { responseType: 'blob' });
        return URL.createObjectURL(r.data);
    },
    waTestProvider: (settings?: WaSettingsIn) => client.post<WaCheck>('/whatsapp/test/provider', { settings }).then(r => r.data),
    waMetaSubscribe: (settings?: WaSettingsIn) => client.post<WaCheck>('/whatsapp/test/meta-subscribe', { settings }).then(r => r.data),
    waTestPriority: (settings?: WaSettingsIn) => client.post<WaCheck>('/whatsapp/test/priority', { settings }).then(r => r.data),
    waTestSend: (to: string, text?: string) => client.post<WaCheck>('/whatsapp/test/send', { to, ...(text ? { text } : {}) }).then(r => r.data),
    waTestContact: (phone: string) => client.post<WaCheck>('/whatsapp/test/contact', { phone }).then(r => r.data),
    waStatus: () => client.get<WaStatusOut>('/whatsapp/status').then(r => r.data),
    waConversations: (params: { status?: string; q?: string; days?: number; simulated?: boolean }) =>
        client.get<WaConversation[]>('/whatsapp/conversations', { params }).then(r => r.data),
    waConversation: (id: string) => client.get<WaConversationDetail>(`/whatsapp/conversations/${id}`).then(r => r.data),
    // the two WhatsApp bots: counters, limits, kept files (backend routers/bot_admin.py); base = 'whatsapp' | 'wa-relay'
    botStats: (base: BotBase) => client.get<BotStats>(`/${base}/stats`).then(r => r.data),
    botLimits: (base: BotBase, body: BotLimits) => client.put<{ limits: BotLimits }>(`/${base}/limits`, body).then(r => r.data),
    botLimitsMeta: (base: BotBase) => client.post(`/${base}/limits/meta`).then(r => r.data),
    botPurgeFiles: (base: BotBase, before: string) => client.post<{ files: number; bytes: number }>(`/${base}/files/purge`, { before }).then(r => r.data),
    waFileUrl: async (convId: string, fileId: string) => {
        const r = await client.get(`/whatsapp/conversations/${convId}/files/${fileId}`, { responseType: 'blob' });
        return URL.createObjectURL(r.data as Blob);
    },
    waDownloadFile: async (convId: string, fileId: string, filename: string) => {
        const r = await client.get(`/whatsapp/conversations/${convId}/files/${fileId}`, { responseType: 'blob' });
        const url = URL.createObjectURL(r.data);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
    },
    waRetry: (id: string) => client.post(`/whatsapp/conversations/${id}/retry`).then(r => r.data),
    waResolve: (id: string, note: string, ticket_no?: string) =>
        client.post<WaConversation>(`/whatsapp/conversations/${id}/resolve`, { note, ticket_no: ticket_no || null }).then(r => r.data),
    waMessage: (id: string, text: string) => client.post(`/whatsapp/conversations/${id}/message`, { text }).then(r => r.data),
    waEvents: (params: { phone?: string; errors?: boolean; limit?: number }) => client.get<WaEvent[]>('/whatsapp/events', { params }).then(r => r.data),
    waSimSend: (phone: string, text?: string, file?: File) => {
        const form = new FormData();
        form.append('phone', phone);
        if (text) form.append('text', text);
        if (file) form.append('file', file);
        return client.post<{ ok: boolean; phone: string }>('/whatsapp/simulator/send', form).then(r => r.data);
    },
    waSimThread: (phone: string, after = 0) =>
        client.get<{ events: WaEvent[]; pending: number }>('/whatsapp/simulator/thread', { params: { phone, after } }).then(r => r.data),

    // firewalls — FortiGate push (docs/FIREWALL.md)
    // Telephony — the company PBX, provisioning only (routers/telephony.py)
    tpSettings: () => client.get<TpSettings>('/telephony/settings').then(r => r.data),
    tpSaveSettings: (body: TpSettingsIn) => client.put<TpSettings>('/telephony/settings', body).then(r => r.data),
    tpKeypair: () => client.post<TpSettings>('/telephony/settings/keypair').then(r => r.data),
    tpCheck: () => client.post<{ ok: boolean; error?: string; code?: string; status?: TpStatus }>('/telephony/settings/check').then(r => r.data),
    tpStatus: () => client.get<TpStatus>('/telephony/status').then(r => r.data),
    tpExtensions: () => client.get<TpExtension[]>('/telephony/extensions').then(r => r.data),
    tpUsers: () => client.get<TpUser[]>('/telephony/users').then(r => r.data),
    tpSetExtension: (userId: string, extension: string | null) => client.put(`/telephony/users/${userId}/extension`, { extension }).then(r => r.data),
    tpPhones: () => client.get<TpPhonesData>('/telephony/phones').then(r => r.data),
    tpUnknown: () => client.get<TpUnknownData>('/telephony/unknown').then(r => r.data),
    tpAddPhone: (body: TpPhoneIn) => client.post<{ phone: TpPhone } & TpPutResult>('/telephony/phones', body).then(r => r.data),
    tpAssignPhone: (body: TpPhoneIn) => client.post<{ phone: TpPhone } & TpPutResult>('/telephony/phones/assign', body).then(r => r.data),
    tpEditPhone: (mac: string, body: { ext: string; model?: string; note?: string }) => client.put<{ phone: TpPhone } & TpPutResult>(`/telephony/phones/${mac}`, body).then(r => r.data),
    tpDeletePhone: (mac: string) => client.delete<TpPutResult>(`/telephony/phones/${mac}`).then(r => r.data),
    tpImportPhones: () => client.post<{ added: number }>('/telephony/phones/import').then(r => r.data),
    tpSyncPhones: (direction: 'to_pbx' | 'from_pbx', opts: { confirm?: boolean; confirm_removals?: boolean } = {}) =>
        client.post<TpPutResult>('/telephony/phones/sync', { direction, ...opts }).then(r => r.data),
    tpTemplate: () => client.get<TpTemplate>('/telephony/template').then(r => r.data),
    tpTemplateUnmirror: () => client.post<{ xml: string; changed: { id: string; old: string; new: string }[] }>('/telephony/template/unmirror').then(r => r.data),
    tpTemplatePreview: (xml: string) => client.post<TpTemplatePreview>('/telephony/template/preview', { xml }).then(r => r.data),
    tpTemplateSave: (xml: string) => client.put<{ settings: number; dropped: string[]; version: TpTemplateVersion }>('/telephony/template', { xml }).then(r => r.data),
    tpTemplateVersion: (id: number) => client.get<TpTemplateVersion & { xml: string }>(`/telephony/template/versions/${id}`).then(r => r.data),
    tpTemplateRestore: (id: number) => client.post<{ settings: number; dropped: string[]; version: TpTemplateVersion }>(`/telephony/template/versions/${id}/restore`).then(r => r.data),
    tpCalls: (params: TpCallsQuery) => client.get<TpCallsData>('/telephony/calls', { params }).then(r => r.data),
    tpAmi: () => client.get<TpAmi>('/telephony/ami').then(r => r.data),
    tpAmiSave: (d: TpAmiIn) => client.put<TpAmi>('/telephony/ami', d).then(r => r.data),
    tpAmiKeypair: () => client.post<TpAmi>('/telephony/ami/keypair').then(r => r.data),
    tpRotateSecret: (ext: string) => client.post<{ ext: string; rotated: boolean; devices: number | null; protected_s: number | null; resync_sent: number | null }>(`/telephony/ext/${encodeURIComponent(ext)}/rotate`, { confirm: true }).then(r => r.data),
    tpAdminPwd: () => client.get<TpAdminPwd>('/telephony/admin-password').then(r => r.data),
    tpAdminPwdSet: (password: string) => client.post<TpAdminPwd>('/telephony/admin-password', { password, confirm: true }).then(r => r.data),
    tpAdminPwdReveal: () => client.post<{ password: string }>('/telephony/admin-password/reveal').then(r => r.data.password),
    tpBlf: () => client.get<TpBlf>('/telephony/blf').then(r => r.data),
    tpBlfSave: (rows: TpBlfRow[]) => client.put<{ rows: TpBlfRow[] }>('/telephony/blf', { rows }).then(r => r.data),
    tpBlfGenerate: () => client.post<{ xml: string; changed: { id: string; old: string; new: string }[]; slots: number }>('/telephony/blf/generate').then(r => r.data),
    tpStats: (days: number) => client.get<TpStats>('/telephony/stats', { params: { days } }).then(r => r.data),
    tpCompanyReport: (month: string) => client.get<TpCompanyReport>('/telephony/stats/companies', { params: { month } }).then(r => r.data),
    tpMyDevices: () => client.get<TpMyDevices>('/telephony/me/devices').then(r => r.data),
    tpDial: (id: string, device?: string | null) => client.post<{ ext: string; number: string; device: string | null }>(`/telephony/calls/${id}/dial`, { device: device || null }).then(r => r.data),
    tpCallback: (id: string, done: boolean) => client.post<{ callback_at: string | null; callback_by: string | null }>(`/telephony/calls/${id}/callback`, { done }).then(r => r.data),
    tpNumberInfo: (number: string, company_id?: string | null) => client.get<TpNumberInfo>('/telephony/numbers/info', { params: { number, company_id: company_id || undefined } }).then(r => r.data),
    tpUnbindNumber: (number_key: string) => client.delete<{ calls_updated: number }>(`/telephony/numbers/${number_key}`).then(r => r.data),
    tpBindNumber: (number: string, company_id: string, employee_id?: string | null) => client.post<{ number_key: string; calls_updated: number }>('/telephony/numbers', { number, company_id, employee_id: employee_id || null }).then(r => r.data),
    tpSimulate: (body: { direction?: string; external_number: string; ext?: string; state?: string }) => client.post<{ id: string; match: string; company_id: string | null }>('/telephony/calls/simulate', body).then(r => r.data),
    tpSimulateState: (id: string, state: string) => client.post<{ state: string }>(`/telephony/calls/${id}/simulate`, { state }).then(r => r.data),
    tpLive: () => client.get<TpLive>('/telephony/live').then(r => r.data),
    tpSetPopup: (mode: string) => client.put<{ mode: string }>('/telephony/me/popup', { mode }).then(r => r.data),
    tpMonitor: () => client.get<TpMonitor>('/telephony/monitor').then(r => r.data),
    tpRestrictions: (refresh = false) => client.get<TpRestrictions>('/telephony/restrictions', { params: refresh ? { refresh: true } : {} }).then(r => r.data),
    tpRestrictionPreview: (op: TpChangeOp, args: Record<string, unknown>) => client.post<TpChangePreview>('/telephony/restrictions/preview', { op, args }).then(r => r.data),
    tpRestrictionApply: (op: TpChangeOp, args: Record<string, unknown>, reason: string, digest: string) => client.post<TpChangeApplied>('/telephony/restrictions/apply', { op, args, reason, digest }).then(r => r.data),
    // «עוזר קולי» (routers/voice_ai.py)
    vaStatus: () => client.get<VaStatus>('/voice-ai/status').then(r => r.data),
    vaSettings: () => client.get<VaSettings>('/voice-ai/settings').then(r => r.data),
    vaSaveSettings: (body: { mode: string; config: VaConfig; allowed_ips: string[] }) => client.put<VaSettings>('/voice-ai/settings', body).then(r => r.data),
    vaSwitch: (enabled: boolean) => client.post<{ enabled: boolean }>('/voice-ai/switch', { enabled }).then(r => r.data),
    vaSecret: (name: string, value: string | null) => client.put<{ secrets: Record<string, boolean> }>('/voice-ai/secrets', { name, value }).then(r => r.data),
    vaToken: () => client.post<{ token: string; hint: string }>('/voice-ai/token').then(r => r.data),
    vaTestTts: async (text: string) => {
        const r = await client.post('/voice-ai/test/tts', { text }, { responseType: 'blob' });
        return { blob: r.data as Blob, ms: Number(r.headers['x-synth-ms'] || 0) };
    },
    vaTestStt: (file: Blob, providers: string[]) => {
        const fd = new FormData();
        fd.append('file', file, 'test.wav');
        fd.append('providers', providers.join(','));
        return client.post<{ seconds: number; results: VaSttResult[] }>('/voice-ai/test/stt', fd).then(r => r.data);
    },
    vaTestLlm: () => client.post<{ ok: boolean; ms: number; model: string; text: string }>('/voice-ai/test/llm').then(r => r.data),
    vaSimStart: (body: { mode: string; name: string; company: string }) => client.post<{ greeting: string }>('/voice-ai/simulate/start', body).then(r => r.data),
    vaSimulate: (body: { text: string; history: unknown[]; name: string; company: string; caller: string }) => client.post<VaSimReply>('/voice-ai/simulate', body).then(r => r.data),
    vaSimExtract: (text: string) => client.post<VaExtract>('/voice-ai/simulate/extract', { text }).then(r => r.data),
    vaCalls: (params: { q?: string; status?: string; ticket?: string; urgent?: boolean; days?: number; limit?: number; offset?: number }) =>
        client.get<{ total: number; items: VaCallRow[] }>('/voice-ai/calls', { params }).then(r => r.data),
    vaCall: (id: string) => client.get<VaCallFull>(`/voice-ai/calls/${id}`).then(r => r.data),
    vaCallAudio: async (id: string) => (await client.get(`/voice-ai/calls/${id}/audio`, { responseType: 'blob' })).data as Blob,
    vaRetry: (id: string) => client.post<{ ticket_status: string }>(`/voice-ai/calls/${id}/retry`).then(r => r.data),
    vaAck: (id: string) => client.post<{ ack_at: string; ack_by: string }>(`/voice-ai/calls/${id}/ack`).then(r => r.data),
    vaSpend: () => client.get<VaSpend>('/voice-ai/spend').then(r => r.data),
    vaCosts: (params: { calls?: number; minutes?: number; mode?: string }) => client.get<VaCosts>('/voice-ai/costs', { params }).then(r => r.data),
    vaTestVapi: () => client.post<{ ok: boolean; ms: number }>('/voice-ai/test/vapi').then(r => r.data),
    vaLocal: () => client.get<VaLocal>('/voice-ai/local').then(r => r.data),
    vaLocalDownload: (keys: string[]) => client.post<{ queued: string[] }>('/voice-ai/local/download', { keys }).then(r => r.data),
    vaLocalRemove: (key: string) => client.delete<{ removed: string }>(`/voice-ai/local/${key}`).then(r => r.data),
    vaPrompts: () => client.get<{ items: VaPrompt[] }>('/voice-ai/prompts').then(r => r.data),
    vaPromptSave: (key: string, file: Blob) => {
        const fd = new FormData();
        fd.append('file', file, 'prompt.wav');
        return client.put<VaPrompt>(`/voice-ai/prompts/${key}`, fd).then(r => r.data);
    },
    vaPromptRemove: (key: string) => client.delete<{ removed: string }>(`/voice-ai/prompts/${key}`).then(r => r.data),
    vaPromptAudio: async (key: string) => (await client.get(`/voice-ai/prompts/${key}/audio`, { responseType: 'blob' })).data as Blob,
    tpSecurity: () => client.get<TpSecurity>('/telephony/security').then(r => r.data),
    tpLines: () => client.get<TpLines>('/telephony/lines').then(r => r.data),
    tpSecuritySave: (body: TpSecuritySettings) => client.put<TpSecurity>('/telephony/security', body).then(r => r.data),
    tpSecurityAck: (id: string) => client.post<TpSecurityEvent>(`/telephony/security/events/${id}/ack`).then(r => r.data),
    tpSecurityAckAll: (kind?: string) => client.post<TpSecurity>('/telephony/security/ack-all', null, { params: kind ? { kind } : undefined }).then(r => r.data),
    tpMonitorSave: (body: TpMonitorSettings) => client.put<TpMonitor>('/telephony/monitor', body).then(r => r.data),
    tpCert: () => client.get<TpCert>('/telephony/cert').then(r => r.data),
    tpCertRenew: () => client.post<{ queued: boolean }>('/telephony/cert/renew').then(r => r.data),
    tpCertSettings: (body: { auto: boolean; email: string }) => client.put<TpCert>('/telephony/cert/settings', body).then(r => r.data),
    tpProvision: () => client.get<TpProvision>('/telephony/provision').then(r => r.data),
    // a PNG of a Linphone link (= a SIP password): one response, no-store; the page shows it and lets it go
    tpQr: (ext: string) => client.post<Blob>('/telephony/provision/qr', { ext }, { responseType: 'blob' }).then(r => r.data),
    /** the QR and the link itself (Linphone on a computer takes the link) — never stored or logged, shown for 5 minutes */
    tpQrLink: (ext: string) => client.post<{ qr: string; link: string }>('/telephony/provision/qr', { ext, format: 'json' }).then(r => r.data),
    tpSearch: (q: string) => client.get<TpSearchRow[]>('/telephony/search', { params: { q } }).then(r => r.data),
    // ScreenConnect — the computers of the customers, read-only (routers/screenconnect.py)
    // «קריאות שירות» — the Priority tickets (routers/service_calls.py)
    svcSettings: () => client.get<SvcSettings>('/service-calls/settings').then(r => r.data),
    svcSaveSettings: (data: SvcSettingsIn) => client.put<SvcSettings>('/service-calls/settings', data).then(r => r.data),
    svcSyncNow: () => client.post<{ queued: boolean }>('/service-calls/sync').then(r => r.data),
    svcTechnicians: () => client.get<SvcTechnicians>('/service-calls/technicians').then(r => r.data),
    svcSetTechnician: (userId: string, priority_login: string | null) =>
        client.put<{ id: string; priority_login: string | null }>(`/service-calls/technicians/${userId}`, { priority_login }).then(r => r.data),
    svcTickets: (params: SvcTicketQuery) => client.get<SvcTicketList>('/service-calls/tickets', { params }).then(r => r.data),
    svcTicket: (docno: string) => client.get<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}`).then(r => r.data),
    svcRefresh: (docno: string) => client.post<{ queued: boolean; at: string }>(`/service-calls/tickets/${encodeURIComponent(docno)}/refresh`).then(r => r.data),
    svcTake: (docno: string, version: number) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/take`, { version }).then(r => r.data),
    svcMove: (docno: string, data: { version: number; state: string; wait_reason?: string; wait_note?: string; follow_up_at?: string; remind?: boolean; due_mode?: SvcDueMode; close_code?: string; duplicate_of?: string; override_reason?: string;
        /** «שליחת מייל ללקוח» from «המתנה» (owner 2026-12-01); `mail_to` — for this send only */
        mail?: boolean; mail_to?: string }) =>
        client.post<SvcReplyResult>(`/service-calls/tickets/${encodeURIComponent(docno)}/state`, data).then(r => r.data),
    svcOutboxRetry: (docno: string, id: number) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/outbox/${id}/retry`).then(r => r.data),
    svcReply: (docno: string, text: string, email = false) => client.post<SvcReplyResult>(`/service-calls/tickets/${encodeURIComponent(docno)}/reply`, { text, email }).then(r => r.data),
    svcNote: (docno: string, text: string, mentions: { user_id: string; kind: 'info' | 'answer'; due_at?: string }[] = []) =>
        client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/notes`, { text, mentions }).then(r => r.data),
    svcFollow: (docno: string, on: boolean, userId?: string) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/follow`, { on, user_id: userId || null }).then(r => r.data),
    svcMentionAnswer: (id: number, text: string) => client.post<SvcTicketCard>(`/service-calls/mentions/${id}/answer`, { text }).then(r => r.data),
    svcMentionSeen: (id: number) => client.post<SvcTicketCard>(`/service-calls/mentions/${id}/seen`).then(r => r.data),
    svcRelease: (docno: string, version: number, reason?: string) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/release`, { version, reason }).then(r => r.data),
    svcTransfer: (docno: string, version: number, data: SvcTransferIn) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/transfer`, { version, ...data }).then(r => r.data),
    svcTransferAct: (id: number, act: 'accept' | 'decline' | 'cancel', answer?: string) => client.post<SvcTicketCard>(`/service-calls/transfers/${id}/${act}`, act === 'decline' ? { answer } : {}).then(r => r.data),
    svcAgreements: (companyId?: string) => client.get<SvcAgreements>('/service-calls/agreements', { params: companyId ? { company_id: companyId } : {} }).then(r => r.data),
    svcAgreementSave: (data: SvcAgreementIn, id?: number) =>
        (id ? client.put<SvcAgreements>(`/service-calls/agreements/${id}`, data) : client.post<SvcAgreements>('/service-calls/agreements', data)).then(r => r.data),
    svcAgreementVersions: (id: number) => client.get<{ versions: SvcAgreementVersion[] }>(`/service-calls/agreements/${id}/versions`).then(r => r.data.versions),
    svcAgreementContacts: (companyId: string) => client.get<{ id: string; name: string }[]>(`/service-calls/agreements/contacts/${companyId}`).then(r => r.data),
    svcPlanSave: (data: { name: string; terms: SvcTerms; active: boolean }, id?: number) =>
        (id ? client.put<SvcAgreements>(`/service-calls/plans/${id}`, data) : client.post<SvcAgreements>('/service-calls/plans', data)).then(r => r.data),
    svcCompany: (companyId: string, params: { active?: boolean; page?: number; page_size?: number }) =>
        client.get<SvcCompanyView>(`/service-calls/company/${companyId}`, { params }).then(r => r.data),
    svcReport: (params: SvcReportQuery) => client.get<SvcReport>('/service-calls/reports/summary', { params }).then(r => r.data),
    svcReportTickets: (params: SvcReportQuery & { metric: string; key?: string }) =>
        client.get<{ metric: string; label: string; rows: SvcReportRow[]; limit: number; can_open: boolean }>('/service-calls/reports/tickets', { params }).then(r => r.data),
    svcReportExport: async (params: SvcReportQuery & { kind: 'tickets' | 'time'; metric?: string; key?: string; format?: 'csv' | 'xlsx' }) => {
        const r = await client.get('/service-calls/reports/export', { params, responseType: 'blob' });
        const url = window.URL.createObjectURL(new Blob([r.data], { type: params.format === 'xlsx' ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' : 'text/csv' }));
        const name = /filename=([^;]+)/.exec(String(r.headers['content-disposition'] || ''))?.[1]?.replace(/"/g, '').trim();
        const a = document.createElement('a');
        a.href = url;
        a.setAttribute('download', name || 'service-calls.csv');
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
    },
    svcCallLink: (docno: string, callId: string) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/calls/${callId}`).then(r => r.data),
    svcCallUnlink: (docno: string, callId: string) => client.delete<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/calls/${callId}`).then(r => r.data),
    svcCallTime: (docno: string, callId: string) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/calls/${callId}/time`).then(r => r.data),
    svcCallTickets: (callId: string) => client.get<{ tickets: SvcCallTicket[] }>(`/service-calls/calls/${callId}/tickets`).then(r => r.data.tickets),
    svcDeviceSearch: (docno: string, q: string) => client.get<{ devices: SvcDevice[]; no_company: boolean }>(`/service-calls/tickets/${encodeURIComponent(docno)}/devices/search`, { params: { q } }).then(r => r.data),
    svcDeviceLink: (docno: string, source: string, key: string) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/devices`, { source, key }).then(r => r.data),
    svcDeviceUnlink: (docno: string, id: number) => client.delete<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/devices/${id}`).then(r => r.data),
    svcDeviceHistory: (docno: string, id: number) =>
        client.get<{ tickets: { docno: string; details: string | null; state_label: string; started_at: string | null; current: boolean }[] }>(`/service-calls/tickets/${encodeURIComponent(docno)}/devices/${id}/tickets`).then(r => r.data.tickets),
    svcKmsDraft: (docno: string) => client.post<{ title: string; text: string; removed: { key: string; label: string; count: number }[] }>(`/service-calls/tickets/${encodeURIComponent(docno)}/kms/draft`).then(r => r.data),
    svcKmsSave: (docno: string, data: { title: string; text: string; checked: boolean }) =>
        client.post<{ article_id: string; link: string; removed: Record<string, number> }>(`/service-calls/tickets/${encodeURIComponent(docno)}/kms`, data).then(r => r.data),
    svcIncidents: (state?: 'open' | 'closed') => client.get<{ incidents: SvcIncidentRow[]; can_manage: boolean }>('/service-calls/incidents', { params: state ? { state } : {} }).then(r => r.data),
    svcIncident: (id: number) => client.get<SvcIncident>(`/service-calls/incidents/${id}`).then(r => r.data),
    svcIncidentCreate: (data: { title: string; notes: string; docnos: string[] }) => client.post<SvcIncident>('/service-calls/incidents', data).then(r => r.data),
    svcIncidentAdd: (id: number, docnos: string[]) => client.post<SvcIncident>(`/service-calls/incidents/${id}/tickets`, { docnos }).then(r => r.data),
    svcIncidentRemove: (id: number, docno: string) => client.delete<SvcIncident>(`/service-calls/incidents/${id}/tickets/${encodeURIComponent(docno)}`).then(r => r.data),
    svcIncidentUpdate: (id: number, text: string, dry_run: boolean) => client.post<SvcIncidentPlan>(`/service-calls/incidents/${id}/update`, { text, dry_run }).then(r => r.data),
    svcIncidentClose: (id: number) => client.post<SvcIncident>(`/service-calls/incidents/${id}/close`).then(r => r.data),
    svcDialOptions: (docno: string) => client.get<{ can: boolean; numbers: { which: string; label: string; number: string }[] }>(`/service-calls/tickets/${encodeURIComponent(docno)}/dial`).then(r => r.data),
    svcDial: (docno: string, which: string, device?: string | null) =>
        client.post<{ ext: string; number: string; device: string | null }>(`/service-calls/tickets/${encodeURIComponent(docno)}/dial`, { which, device: device || null }).then(r => r.data),
    svcLabReceipt: (jobId: number) => client.get<{ docno: string; company: string | null; details: string | null; received_at: string | null; received_by: string | null;
        device: { kind: string | null; model: string | null; serial: string | null; name: string | null } | null; received_items: string | null; condition: string | null;
        complaint: string | null; how_arrived: string | null; link: string; qr: string }>(`/service-calls/lab/${jobId}/receipt`).then(r => r.data),
    svcHealth: () => client.get<SvcHealth>('/service-calls/health').then(r => r.data),
    svcHistoryStart: (months: number) => client.post<SvcHealth>('/service-calls/history/start', { months }).then(r => r.data),
    svcHistoryCancel: () => client.post<SvcHealth>('/service-calls/history/cancel').then(r => r.data),
    svcSlaReapply: () => client.post<{ tickets: number }>('/service-calls/settings/sla/reapply').then(r => r.data),
    svcHolidays: (year: number) => client.post<{ added: number; settings: SvcSettings }>('/service-calls/settings/holidays', { year }).then(r => r.data),
    svcSlaExplain: (docno: string, markId: number, text: string) =>
        client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/sla/${markId}/explain`, { text }).then(r => r.data),
    svcChecklists: () => client.get<{ checklists: SvcChecklistRow[] }>('/service-calls/checklists').then(r => r.data),
    svcChecklistSave: (data: { title: string; items: SvcChecklistItem[]; active: boolean }, id?: number) =>
        (id ? client.put<{ checklists: SvcChecklistRow[] }>(`/service-calls/checklists/${id}`, data) : client.post<{ checklists: SvcChecklistRow[] }>('/service-calls/checklists', data)).then(r => r.data),
    svcChecklistDelete: (id: number) => client.delete<{ checklists: SvcChecklistRow[] }>(`/service-calls/checklists/${id}`).then(r => r.data),
    svcActionTpls: () => client.get<SvcActionTpls>('/service-calls/action-templates').then(r => r.data),
    svcActionTplSave: (data: SvcActionTpl, id?: number) =>
        (id ? client.put<SvcActionTpls>(`/service-calls/action-templates/${id}`, data) : client.post<SvcActionTpls>('/service-calls/action-templates', data)).then(r => r.data),
    svcActionTplDelete: (id: number) => client.delete<SvcActionTpls>(`/service-calls/action-templates/${id}`).then(r => r.data),
    svcTicketChecklist: (docno: string, data: { checklist_id?: number; procedure_id?: string; items?: SvcChecklistItem[]; assignee_id?: string }) =>
        client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/checklist`, data).then(r => r.data),
    svcRunAction: (docno: string, data: SvcRunAction) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/action`, data).then(r => r.data),
    svcViews: () => client.get<SvcViews>('/service-calls/views').then(r => r.data),
    svcViewSave: (name: string, query: SvcViewQuery, shared = false) => client.post<SvcViews>('/service-calls/views', { name, query, shared }).then(r => r.data),
    svcViewDelete: (id: number) => client.delete<SvcViews>(`/service-calls/views/${id}`).then(r => r.data),
    svcBulk: (data: { action: 'assign' | 'release' | 'tag_add' | 'tag_remove' | 'due' | 'state'; docnos: string[]; user_id?: string; note?: string; tag?: string; due_at?: string | null;
        state?: string; close_code?: string; wait_reason?: string; follow_up_at?: string; dry_run: boolean }) => client.post<SvcBulkResult>('/service-calls/bulk', data).then(r => r.data),
    svcTags: (docno: string, data: { add?: string[]; remove?: string[] }) => client.put<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/tags`, data).then(r => r.data),
    svcDue: (docno: string, due_at: string | null) => client.put<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/due`, { due_at }).then(r => r.data),
    svcReplyFiles: (docno: string, text: string, files: File[], email = false) => { const fd = new FormData(); fd.append('text', text); fd.append('email', email ? 'true' : 'false'); files.forEach(f => fd.append('files', f)); return client.post<SvcReplyResult>(`/service-calls/tickets/${encodeURIComponent(docno)}/reply-files`, fd).then(r => r.data); },
    svcFileUpload: (docno: string, file: File) => { const fd = new FormData(); fd.append('file', file); return client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/files`, fd).then(r => r.data); },
    svcQuoteFileUpload: (quoteId: number, kind: 'quote' | 'quote_ok', file: File) => { const fd = new FormData(); fd.append('file', file); fd.append('kind', kind); return client.post<SvcTicketCard>(`/service-calls/quotes/${quoteId}/files`, fd).then(r => r.data); },
    svcVisitFileUpload: (visitId: number, file: File) => { const fd = new FormData(); fd.append('file', file); return client.post<SvcVisit>(`/service-calls/visits/${visitId}/files`, fd).then(r => r.data); },
    svcAgreementFileUpload: (agreementId: number, file: File) => { const fd = new FormData(); fd.append('file', file); return client.post<SvcAgreements>(`/service-calls/agreements/${agreementId}/files`, fd).then(r => r.data); },
    svcFileRemove: (id: number) => client.delete(`/service-calls/files/${id}`).then(r => r.data),
    svcFileDownload: async (id: number, name: string) => {
        const r = await client.get(`/service-calls/files/${id}`, { responseType: 'blob' });
        const url = window.URL.createObjectURL(r.data as Blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = name;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    svcPrioFileFetch: (docno: string, id: number) => client.post<SvcPrioFile & { ready: boolean }>(`/service-calls/tickets/${encodeURIComponent(docno)}/prio-files/${id}/fetch`).then(r => r.data),
    svcPrioFileDownload: async (id: number, name: string) => {
        const r = await client.get(`/service-calls/prio-files/${id}`, { responseType: 'blob' });
        const url = window.URL.createObjectURL(r.data as Blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = name;
        a.click();
        window.URL.revokeObjectURL(url);
    },
    svcAssist: (docno: string, kind: 'summary' | 'draft' | 'similar', instruction = '') => client.post<SvcAssistResult>(`/service-calls/tickets/${encodeURIComponent(docno)}/assist/${kind}`, { instruction }).then(r => r.data),
    svcNoticePreview: (docno: string) => client.get<SvcNoticePreview>(`/service-calls/tickets/${encodeURIComponent(docno)}/notice`).then(r => r.data),
    svcNoticeSend: (docno: string, data: { subject: string; body: string; survey: boolean }) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/notice`, data).then(r => r.data),
    surveyGet: (token: string) => client.get<{ docno: string; details: string | null; answered: boolean; rating: number | null }>(`/public/survey/${encodeURIComponent(token)}`).then(r => r.data),
    surveyAnswer: (token: string, rating: number, comment: string) => client.post<{ ok: boolean }>(`/public/survey/${encodeURIComponent(token)}`, { rating, comment }).then(r => r.data),
    svcTagsInUse: () => client.get<{ tags: string[] }>('/service-calls/tags').then(r => r.data),
    svcPeople: () => client.get<{ id: string; name: string; username: string }[]>('/service-calls/people').then(r => r.data),
    svcTimerStart: (docno: string, sw = false) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/timer/start`, { switch: sw }).then(r => r.data),
    svcTimerStop: (data: { description?: string; kind?: string }) => client.post<SvcMyTimer>('/service-calls/timer/stop', data).then(r => r.data),
    svcMyTimer: () => client.get<SvcMyTimer>('/service-calls/timer').then(r => r.data),
    svcTimeAdd: (docno: string, data: { started_at: string; ended_at: string; kind: string; description?: string; reason: string }) =>
        client.post<SvcTicketCard & { warnings: string[] }>(`/service-calls/tickets/${encodeURIComponent(docno)}/time`, data).then(r => r.data),
    svcTimeDelete: (id: number, reason: string) => client.delete<SvcTicketCard>(`/service-calls/time/${id}`, { params: { reason } }).then(r => r.data),
    svcToOnsite: (docno: string, data: Record<string, unknown>) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/onsite`, data).then(r => r.data),
    svcToQuote: (docno: string, data: Record<string, unknown>) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/quote`, data).then(r => r.data),
    svcToLab: (docno: string, data: Record<string, unknown>) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/lab`, data).then(r => r.data),
    svcField: (day?: string) => client.get<{ day: string; can_plan_others: boolean; can_write: boolean; pool: SvcVisit[]; planned: SvcVisit[] }>('/service-calls/field', { params: { day } }).then(r => r.data),
    svcVisitEdit: (id: number, data: Record<string, unknown>) => client.put<SvcVisit>(`/service-calls/visits/${id}`, data).then(r => r.data),
    svcQuoteEdit: (id: number, data: Record<string, unknown>) => client.put<SvcQuote>(`/service-calls/quotes/${id}`, data).then(r => r.data),
    svcQuotePrioPdf: (id: number) => client.post<SvcQuote>(`/service-calls/quotes/${id}/prio-pdf`).then(r => r.data),
    svcLabEdit: (id: number, data: Record<string, unknown>) => client.put<SvcLab>(`/service-calls/lab/${id}`, data).then(r => r.data),
    /** «החזרה לתור» (owner 2026-11-23): the chosen visits / quotes / lab jobs leave their board */
    svcRoutesBack: (kind: 'onsite' | 'quote' | 'lab', ids: number[]) => client.post<{ done: string[]; skipped: { docno: string; why: string }[] }>('/service-calls/routes/back', { kind, ids }).then(r => r.data),
    svcPlan: (data: { day: string; user_id: string; visit_ids: number[] }) => client.post<{ planned: number }>('/service-calls/field/plan', data).then(r => r.data),
    svcMyField: (day?: string) => client.get<{ day: string; today?: string; visits: SvcVisit[]; outcomes: Record<string, string> }>('/service-calls/field/my', { params: { day } }).then(r => r.data),
    svcVisit: (id: number, act: 'arrive' | 'leave' | 'unplan') => client.post<SvcVisit>(`/service-calls/visits/${id}/${act}`).then(r => r.data),
    svcVisitOutcome: (id: number, outcome: string, note?: string) => client.post<SvcVisit>(`/service-calls/visits/${id}/outcome`, { outcome, note }).then(r => r.data),
    svcLabBoard: () => client.get<{ steps: Record<string, string>; can_write: boolean; jobs: SvcLab[] }>('/service-calls/lab').then(r => r.data),
    svcLabStep: (id: number, data: { step: string; part?: string; part_eta?: string; return_how?: string; returned_to?: string }) => client.post<SvcLab>(`/service-calls/lab/${id}/step`, data).then(r => r.data),
    svcQuotes: () => client.get<{ steps: Record<string, string>; can_write: boolean; quotes: SvcQuote[] }>('/service-calls/quotes').then(r => r.data),
    svcQuoteStep: (id: number, data: { step: string; prio_number?: string; valid_until?: string; answer_by?: string; answer_how?: string; decline_reason?: string }) => client.post<SvcQuote>(`/service-calls/quotes/${id}`, data).then(r => r.data),
    svcDuty: () => client.get<SvcDuty>('/service-calls/duty').then(r => r.data),
    svcAssignedMine: () => client.get<{ items: SvcAssigned[] }>('/service-calls/assigned/mine').then(r => r.data),
    svcSetDuty: (user_id: string, day?: string) => client.put<SvcDuty>('/service-calls/duty', { user_id, day }).then(r => r.data),
    svcClearDuty: (day?: string) => client.delete<SvcDuty>('/service-calls/duty', { params: { day } }).then(r => r.data),
    svcAssign: (docno: string, version: number, user_id: string, note?: string, helper_ids?: string[]) =>
        client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/assign`, { version, user_id, note, ...(helper_ids ? { helper_ids } : {}) }).then(r => r.data),
    svcHelpers: (docno: string, user_ids: string[]) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/helpers`, { user_ids }).then(r => r.data),
    svcDashboard: () => client.get<SvcDashboard>('/service-calls/dashboard').then(r => r.data),
    svcTemplates: () => client.get<{ vars: Record<string, string>; templates: SvcTemplateRow[] }>('/service-calls/templates').then(r => r.data),
    svcTemplateSave: (data: { title: string; body: string; active: boolean }, id?: number) =>
        (id ? client.put<{ vars: Record<string, string>; templates: SvcTemplateRow[] }>(`/service-calls/templates/${id}`, data) : client.post<{ vars: Record<string, string>; templates: SvcTemplateRow[] }>('/service-calls/templates', data)).then(r => r.data),
    svcTemplateDelete: (id: number) => client.delete<{ vars: Record<string, string>; templates: SvcTemplateRow[] }>(`/service-calls/templates/${id}`).then(r => r.data),
    svcTaskAdd: (docno: string, data: { title: string; assignee_id?: string; due_at?: string; required?: boolean; description?: string; priority?: string; due_mode?: SvcDueMode }) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/tasks`, data).then(r => r.data),
    svcTaskDone: (id: number, done: boolean) => client.post<SvcTicketCard>(`/service-calls/tasks/${id}/done`, { done }).then(r => r.data),
    svcTaskDelete: (id: number) => client.delete<SvcTicketCard>(`/service-calls/tasks/${id}`).then(r => r.data),
    /** «משימות» (owner 2026-11-28) */
    svcTasks: (p: { scope?: string; kind?: string; assignee?: string; q?: string; docno?: string; company?: string }) => client.get<SvcTaskList>('/service-calls/tasks', { params: p }).then(r => r.data),
    svcTaskPeople: () => client.get<{ id: string; name: string; access: boolean }[]>('/service-calls/tasks/people').then(r => r.data),
    svcTaskCreate: (data: SvcTaskIn & { docno?: string; company_id?: string }) => client.post<SvcTask>('/service-calls/tasks', data).then(r => r.data),
    svcTaskEdit: (id: number, data: Partial<SvcTaskIn>) => client.put<SvcTask>(`/service-calls/tasks/${id}`, data).then(r => r.data),
    svcTaskResolve: (id: number, data: { note?: string; close_ticket?: boolean; close_code?: string }) => client.post<SvcTask>(`/service-calls/tasks/${id}/resolve`, data).then(r => r.data),
    svcTaskCancel: (id: number, reason: string) => client.post<SvcTask>(`/service-calls/tasks/${id}/cancel`, { reason }).then(r => r.data),
    svcTaskReopen: (id: number) => client.post<SvcTask>(`/service-calls/tasks/${id}/reopen`).then(r => r.data),
    // «משימות», 2nd round (owner 2026-11-28)
    svcTask: (id: number) => client.get<SvcTaskDetail>(`/service-calls/tasks/${id}`).then(r => r.data),
    svcTaskComment: (id: number, text: string) => client.post<SvcTaskDetail>(`/service-calls/tasks/${id}/comments`, { text }).then(r => r.data),
    svcTaskFile: (id: number, file: File) => {
        const form = new FormData();
        form.append('file', file);
        return client.post<SvcTaskDetail>(`/service-calls/tasks/${id}/files`, form).then(r => r.data);
    },
    svcTaskBulk: (data: { ids: number[]; action: string; value?: string | null; note?: string; mode?: SvcDueMode }) =>
        client.post<{ done: number[]; refused: { id: number; title: string; why: string }[] }>('/service-calls/tasks/bulk', data).then(r => r.data),
    svcTaskTemplates: () => client.get<{ items: SvcTaskTemplate[]; can_edit: boolean; enabled: boolean }>('/service-calls/tasks/templates').then(r => r.data),
    svcTaskTemplateSave: (data: SvcTaskTemplateIn, id?: number) =>
        (id ? client.put<SvcTaskTemplate>(`/service-calls/tasks/templates/${id}`, data) : client.post<SvcTaskTemplate>('/service-calls/tasks/templates', data)).then(r => r.data),
    svcTaskPrefs: () => client.get<SvcTaskPrefs>('/service-calls/tasks/prefs').then(r => r.data),
    svcTaskPrefsSet: (digest: boolean) => client.put<SvcTaskPrefs>('/service-calls/tasks/prefs', { digest }).then(r => r.data),
    svcTaskDigestTest: () => client.post<{ sent: number }>('/service-calls/tasks/digest/test').then(r => r.data),
    svcTaskRecurring: () => client.get<SvcTaskRecurrences>('/service-calls/tasks/recurring').then(r => r.data),
    svcTaskRecurringSave: (data: SvcTaskRecurrenceIn, id?: number) =>
        (id ? client.put<SvcTaskRecurrences>(`/service-calls/tasks/recurring/${id}`, data) : client.post<SvcTaskRecurrences>('/service-calls/tasks/recurring', data)).then(r => r.data),
    svcTaskReport: (days: number) => client.get<SvcTaskReport>('/service-calls/tasks/report', { params: { days } }).then(r => r.data),
    // «תזכורת» (owner 2026-11-28, 3rd round)
    svcTaskReminderSet: (id: number, data: { at: string; note?: string; wait?: boolean }) => client.put<SvcTask>(`/service-calls/tasks/${id}/reminder`, data).then(r => r.data),
    svcTaskReminderClear: (id: number) => client.delete<SvcTask>(`/service-calls/tasks/${id}/reminder`).then(r => r.data),
    svcRemindersMine: () => client.get<SvcRemindersMine>('/service-calls/tasks/reminders/mine').then(r => r.data),
    svcReminderAck: (id: number, take = false) => client.post<{ ok: boolean; taken: boolean }>(`/service-calls/tasks/reminders/${id}/ack`, { take }).then(r => r.data),
    svcCompanyTasks: (companyId: string) => client.get<SvcCompanyTasks>(`/service-calls/tasks/company/${companyId}`).then(r => r.data),
    svcMyDay: () => client.get<SvcMyDay>('/service-calls/my-day').then(r => r.data),
    svcHeartbeat: () => client.post<SvcPresence>('/service-calls/presence/heartbeat').then(r => r.data),
    svcPresence: () => client.get<SvcPresenceTeam>('/service-calls/presence').then(r => r.data),
    svcPresenceMine: (data: SvcPresenceIn) => client.put<SvcPresence>('/service-calls/presence/me', data).then(r => r.data),
    svcPresenceFix: (userId: string, data: SvcPresenceIn) => client.put<SvcPresence>(`/service-calls/presence/${userId}`, data).then(r => r.data),
    svcPresenceHistory: (userId: string, day?: string) => client.get<{ events: SvcPresenceEvent[] }>(`/service-calls/presence/${userId}/history`, { params: { day } }).then(r => r.data),
    svcTv: () => client.get<SvcTv>('/service-calls/tv').then(r => r.data),
    svcOutboxCancel: (docno: string, id: number) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/outbox/${id}/cancel`).then(r => r.data),
    svcUrgency: (docno: string, level: number | null) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/urgency`, { level }).then(r => r.data),
    svcResendClose: (docno: string) => client.post<SvcTicketCard>(`/service-calls/tickets/${encodeURIComponent(docno)}/resend-close`).then(r => r.data),
    scSettings: () => client.get<ScSettings>('/screenconnect/settings').then(r => r.data),
    scSaveSettings: (body: ScSettingsIn) => client.put<ScSettings>('/screenconnect/settings', body).then(r => r.data),
    scCheck: (body: { base_url: string; connect_ip: string; secret?: string; verify_tls: boolean }) =>
        client.post<{ ok: boolean; items?: number; duration_ms?: number; error?: string; details?: { step: string; ok: boolean; text: string }[] }>('/screenconnect/settings/check', body).then(r => r.data),
    scSync: () => client.post<{ queued: boolean }>('/screenconnect/sync').then(r => r.data),
    scSyncStatus: () => client.get<ScSyncStatus>('/screenconnect/sync/status').then(r => r.data),
    scOverview: () => client.get<ScOverview>('/screenconnect/overview').then(r => r.data),
    scMachines: (removed = false) => client.get<ScMachine[]>('/screenconnect/machines', { params: removed ? { removed: 1 } : {} }).then(r => r.data),
    scMachine: (id: string) => client.get<ScMachineFull>(`/screenconnect/machines/${id}`).then(r => r.data),
    scRefreshMachine: (id: string) => client.post<ScMachineFull>(`/screenconnect/machines/${id}/refresh`).then(r => r.data),
    scGroups: () => client.get<ScGroup[]>('/screenconnect/groups').then(r => r.data),
    scLinkGroup: (group_key: string, company_id: string | null) => client.put('/screenconnect/groups/link', { group_key, company_id }).then(r => r.data),
    scCompany: (companyId: string) => client.get<ScCompany>(`/screenconnect/company/${companyId}`).then(r => r.data),
    // C-Data — Microsoft licences (routers/cdata.py): screens read our copy; every change only through /cdata/ops/{kind}
    cdSettings: () => client.get<CdSettings>('/cdata/settings').then(r => r.data),
    cdSaveSettings: (body: CdSettingsIn) => client.put<CdSettings>('/cdata/settings', body).then(r => r.data),
    cdCheck: (body: { base_url?: string; username?: string; password?: string }) =>
        client.post<{ ok: boolean; error: string | null; reseller: string | null; reseller_id: number | null; currency: string | null }>('/cdata/settings/check', body).then(r => r.data),
    cdSetWrites: (enabled: boolean, confirm = '') => client.put<CdSettings>('/cdata/settings/writes', { enabled, confirm }).then(r => r.data),
    cdSync: (part?: string) => client.post<{ queued: boolean }>('/cdata/sync', { part: part || null }).then(r => r.data),
    cdSyncStatus: () => client.get<{ running: boolean; last_sync: CdLastSync }>('/cdata/sync/status').then(r => r.data),
    cdRequests: (limit = 200) => client.get<CdRequestRow[]>('/cdata/requests', { params: { limit } }).then(r => r.data),
    cdOverview: () => client.get<CdOverview>('/cdata/overview').then(r => r.data),
    cdAlerts: () => client.get<CdAlert[]>('/cdata/alerts').then(r => r.data),
    cdCustomers: (includeRemoved = false) => client.get<CdCustomerRow[]>('/cdata/customers', { params: includeRemoved ? { include_removed: true } : {} }).then(r => r.data),
    cdCustomer: (id: number) => client.get<CdCustomerFull>(`/cdata/customers/${id}`).then(r => r.data),
    cdCustomerLive: (id: number) => client.get<CdCustomerLive>(`/cdata/customers/${id}/live`).then(r => r.data),
    cdLink: (id: number, companyId: string) => client.put(`/cdata/customers/${id}/link`, { company_id: companyId }).then(r => r.data),
    cdUnlink: (id: number) => client.delete(`/cdata/customers/${id}/link`).then(r => r.data),
    cdAcceptLinks: (body: { account_ids?: number[]; confidence?: string }) => client.post<{ linked: number }>('/cdata/links/accept', body).then(r => r.data),
    cdSubscriptions: (params: { kind?: string; state?: string; customer_id?: number; include_removed?: boolean } = {}) =>
        client.get<CdSub[]>('/cdata/subscriptions', { params }).then(r => r.data),
    cdSubscription: (id: number, live = true) => client.get<CdSubFull>(`/cdata/subscriptions/${id}`, { params: { live_details: live } }).then(r => r.data),
    cdActionEnum: (id: number, action: string, field: string) =>
        client.get<{ DisplayName?: string; Value: unknown }[]>(`/cdata/subscriptions/${id}/enum`, { params: { action, field } }).then(r => r.data),
    cdUpgradeFields: (id: number, target: string) => client.get<{ Fields?: CdField[] } | CdField[]>(`/cdata/subscriptions/${id}/upgrade-fields`, { params: { target } }).then(r => r.data),
    cdInvoicePeriods: () => client.get<CdInvoicePeriod[]>('/cdata/invoices/periods').then(r => r.data),
    cdInvoices: (params: { period?: string; kind?: string; customer_id?: number }) => client.get<CdInvoiceRow[]>('/cdata/invoices', { params }).then(r => r.data),
    cdAggregation: (params: { year?: number; month?: number; refresh?: boolean }) => client.get<Record<string, unknown>[]>('/cdata/aggregation', { params }).then(r => r.data),
    cdCatalog: (params: { q?: string; marketplace_id?: number; limit?: number }) => client.get<CdCatalogRow[]>('/cdata/catalog', { params }).then(r => r.data),
    cdCatalogInfo: (product: string) => client.get<{ info: unknown; terms: unknown }>('/cdata/catalog/info', { params: { product } }).then(r => r.data),
    cdMarketplaces: () => client.get<CdMarketplace[]>('/cdata/marketplaces').then(r => r.data),
    cdMarketplaceAvailable: (id: number) => client.get<Record<string, unknown>[]>(`/cdata/marketplaces/${id}/available`).then(r => r.data),
    cdMarketplaceServices: (id: number) => client.get<Record<string, unknown>[]>(`/cdata/marketplaces/${id}/services`).then(r => r.data),
    cdProducts: (customerId: number, refresh = false) => client.get<CdProduct[]>('/cdata/purchase/products', { params: { customer_id: customerId, refresh } }).then(r => r.data),
    cdPurchaseForm: (customerId: number, product: string, secondaryParentId?: number) =>
        client.get<CdForm>('/cdata/purchase/form', { params: { customer_id: customerId, product, secondary_parent_id: secondaryParentId } }).then(r => r.data),
    cdPurchaseEnum: (request: Record<string, unknown>) => client.post<{ DisplayName?: string; Value: unknown; Hint?: string }[]>('/cdata/purchase/enum', { request }).then(r => r.data),
    cdValidate: (subscription: Record<string, unknown>) =>
        client.post<{ Result?: string; ErrorDetails?: string; FieldName?: string } | { Result?: string; ErrorDetails?: string; FieldName?: string }[]>('/cdata/purchase/validate', { subscription }).then(r => r.data),
    cdReports: () => client.get<CdReportDef[]>('/cdata/reports').then(r => r.data),
    cdRunReport: (name: string, parameters: Record<string, unknown>) => client.post<CdReportResult>('/cdata/reports/run', { name, parameters }).then(r => r.data),
    cdExportReport: async (name: string, parameters: Record<string, unknown>) => {
        const r = await client.post('/cdata/reports/export.xlsx', { name, parameters }, { responseType: 'blob' });
        saveFile(r.data as Blob, `cdata-${name.replace(/\s+/g, '_').slice(0, 40)}.xlsx`);
    },
    cdExportInvoices: async (period: string, kind: string) => {
        const r = await client.get('/cdata/invoices/export.xlsx', { params: { period, kind }, responseType: 'blob' });
        saveFile(r.data as Blob, `cdata-invoices-${period}-${kind}.xlsx`);
    },
    cdProductAccounts: (product: string) => client.get<Record<string, unknown>[]>('/cdata/product-accounts', { params: { product } }).then(r => r.data),
    cdCreditOrders: (refresh = false) => client.get<Record<string, unknown>[]>('/cdata/admin/credit-orders', { params: { refresh } }).then(r => r.data),
    cdRoles: () => client.get<Record<string, unknown>[]>('/cdata/admin/roles').then(r => r.data),
    cdOwnUsers: () => client.get<Record<string, unknown>[]>('/cdata/admin/users').then(r => r.data),
    cdReseller: () => client.get<Record<string, unknown>>('/cdata/reseller').then(r => r.data),
    cdOperations: (limit = 200) => client.get<CdOperationRow[]>('/cdata/operations', { params: { limit } }).then(r => r.data),
    cdChanges: (params: { source?: string; entity?: string; customer_id?: number; account_id?: number; unreviewed?: boolean; days?: number; limit?: number } = {}) =>
        client.get<CdChangesList>('/cdata/changes', { params }).then(r => r.data),
    cdReviewChanges: (ids: number[], note = '') => client.post<{ reviewed: number }>('/cdata/changes/review', { ids, note }).then(r => r.data),
    cdUnused: () => client.get<CdUnused>('/cdata/unused').then(r => r.data),
    cdPlans: (params: { name?: string; part?: string }) => client.get<CdPlans>('/cdata/plans', { params }).then(r => r.data),
    cdActivity: (params: { category?: string; user?: string; q?: string; failed?: boolean; days?: number; limit?: number } = {}) =>
        client.get<CdActivityList>('/cdata/activity', { params }).then(r => r.data),
    cdPreview: (kind: string, payload: Record<string, unknown>) => client.post<CdPreview>(`/cdata/ops/${kind}/preview`, { payload }).then(r => r.data),
    cdExecute: (kind: string, payload: Record<string, unknown>, reason: string, confirm: boolean | string) =>
        client.post<CdOpResult>(`/cdata/ops/${kind}/execute`, { payload, reason, confirm }).then(r => r.data),
    cdCompany: (companyId: string) => client.get<CdCompanyView>(`/cdata/company/${companyId}`).then(r => r.data),
    fwOverview: () => client.get<FwOverview>('/firewall/overview').then(r => r.data),
    fwCompanies: () => client.get<{ company_id: string; company: string; token_set: boolean; last_push_at: string | null; devices: number }[]>('/firewall/companies').then(r => r.data),
    fwCompany: (cid: string) => client.get<FwCompany>(`/firewall/company/${cid}`).then(r => r.data),
    fwCli: (cid: string, syntax: string, events = true) => client.get<FwCli>(`/firewall/company/${cid}/cli`, { params: { syntax, events } }).then(r => r.data),
    fwNewToken: (cid: string, body: FwCliBody) => client.post<FwCli>(`/firewall/company/${cid}/token`, body).then(r => r.data),
    // one more FortiGate of the company: its own token (backend fw_links) — the others keep working
    fwNewLink: (cid: string, body: FwCliBody) => client.post<FwCli>(`/firewall/company/${cid}/links`, body).then(r => r.data),
    fwLinkToken: (lid: number, body: FwCliBody) => client.post<FwCli>(`/firewall/links/${lid}/token`, body).then(r => r.data),
    fwDeleteLink: (lid: number) => client.delete(`/firewall/links/${lid}`).then(r => r.data),
    fwRevoke: (cid: string) => client.delete(`/firewall/company/${cid}/token`).then(r => r.data),
    fwDevice: (id: number) => client.get<FwDevice>(`/firewall/devices/${id}`).then(r => r.data),
    fwDiagnosis: (id: number) => client.get<FwDiagnosis>(`/firewall/devices/${id}/diagnosis`).then(r => r.data),
    fwRename: (id: number, alias: string | null) => client.put<FwDevice>(`/firewall/devices/${id}/alias`, { alias }).then(r => r.data),
    fwCommands: (events = true, vdoms?: string[]) => client.get<{ daily: string; change: string; removal: string }>('/firewall/commands', { params: { events, vdoms: vdoms?.length ? vdoms.join(',') : undefined } }).then(r => r.data),
    // mail to employees (2026-10-27)
    mailFields: (companyId?: string) => client.get<MailField[]>('/employee-mail/fields', { params: { company_id: companyId } }).then(r => r.data),
    mailTemplates: () => client.get<EmployeeMailTemplate[]>('/employee-mail/templates').then(r => r.data),
    mailTemplateSave: (id: string | null, data: { name: string; subject: string; body: string; attachments: { type: string; id: string }[] }) =>
        (id ? client.put<EmployeeMailTemplate>(`/employee-mail/templates/${id}`, data) : client.post<EmployeeMailTemplate>('/employee-mail/templates', data)).then(r => r.data),
    mailTemplateDelete: (id: string) => client.delete(`/employee-mail/templates/${id}`).then(r => r.data),
    mailUpload: (file: File) => {
        const fd = new FormData(); fd.append('file', file);
        return client.post<{ type: 'file'; id: string; name: string; size: number }>('/employee-mail/files', fd, { headers: { 'Content-Type': 'multipart/form-data' } }).then(r => r.data);
    },
    mailPreview: (companyId: string, body: MailBody) => client.post<MailPreview>(`/employee-mail/companies/${companyId}/preview`, body).then(r => r.data),
    mailSend: (companyId: string, body: MailBody) => client.post<MailSendResult>(`/employee-mail/companies/${companyId}/send`, body).then(r => r.data),
    // «ספריית מסמכים» (2026-10-27)
    docTree: () => client.get<{ folders: DocFolderRow[]; articles: DocShort[] }>('/documents/tree').then(r => r.data),
    docSearch: (q: string) => client.get<(DocShort & { content: string })[]>('/documents/search', { params: { q } }).then(r => r.data),
    docGet: (id: string) => client.get<DocFull>(`/documents/${id}`).then(r => r.data),
    docCreate: (data: { title: string; content?: string; folder_id?: string | null }) => client.post<DocFull>('/documents', data).then(r => r.data),
    docUpload: (file: File, folderId?: string | null) => {
        const fd = new FormData(); fd.append('file', file);
        return client.post<DocShort & { warnings: string[] }>('/documents/upload', fd, { params: { folder_id: folderId || undefined }, headers: { 'Content-Type': 'multipart/form-data' } }).then(r => r.data);
    },
    docUpdate: (id: string, data: { title?: string; content?: string; move?: boolean; folder_id?: string | null }) => client.put<DocFull>(`/documents/${id}`, data).then(r => r.data),
    docReplace: (id: string, file: File) => {
        const fd = new FormData(); fd.append('file', file);
        return client.post<DocFull>(`/documents/${id}/replace`, fd, { headers: { 'Content-Type': 'multipart/form-data' } }).then(r => r.data);
    },
    docDelete: (id: string) => client.delete(`/documents/${id}`).then(r => r.data),
    docDownload: async (id: string, as: 'sent' | 'original' | 'pdf', fallbackName: string) => {
        const r = await client.get(`/documents/${id}/download`, { params: { as }, responseType: 'blob' });
        const cd = String(r.headers['content-disposition'] || '');
        const m = cd.match(/filename\*=UTF-8''([^;]+)/);
        const url = URL.createObjectURL(r.data as Blob);
        const a = document.createElement('a');
        a.href = url; a.download = m ? decodeURIComponent(m[1]) : fallbackName; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 5000);
    },
    docFolderCreate: (data: { name: string; parent_id?: string | null }) => client.post<DocFolderRow>('/documents/folders', data).then(r => r.data),
    docFolderUpdate: (id: string, data: { name?: string; color?: string | null; parent_id?: string | null }) => client.put<DocFolderRow>(`/documents/folders/${id}`, data).then(r => r.data),
    docFolderDelete: (id: string) => client.delete(`/documents/folders/${id}`).then(r => r.data),
    docReorder: (data: KBItemOrderUpdate[]) => client.put('/documents/reorder', data).then(r => r.data),
    fwDeleteDevice: (id: number) => client.delete(`/firewall/devices/${id}`).then(r => r.data),
    fwConfigs: (id: number) => client.get<FwConfigRow[]>(`/firewall/devices/${id}/configs`).then(r => r.data),
    fwDownload: async (cfgId: number, name: string) => {
        const r = await client.get(`/firewall/configs/${cfgId}/download`, { responseType: 'blob' });
        const url = URL.createObjectURL(r.data as Blob);
        const a = document.createElement('a');
        a.href = url; a.download = name; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 5000);
    },
    fwDiff: (a: number, b: number) => client.get<{ from: string; to: string; diff: string; added: number; removed: number }>('/firewall/configs/diff', { params: { a, b } }).then(r => r.data),
    fwSettings: () => client.get<FwSettings>('/firewall/settings').then(r => r.data),
    fwSaveSettings: (body: Partial<FwSettings>) => client.put<FwSettings>('/firewall/settings', body).then(r => r.data),
    fwAdvisories: () => client.get<{ advisories: FwAdvisory[]; refreshed_at: string | null; error: string | null }>('/firewall/advisories').then(r => r.data),
    fwRefreshAdvisories: () => client.post<{ added: number; items: number; exploited: number; catalog?: { models: number; paths: number; errors: number }; catalog_error?: string }>('/firewall/advisories/refresh').then(r => r.data),
    fwSaveAlerts: (alerts: FwAlertsCfg) => client.put<FwAlertsCfg>('/firewall/settings/alerts', { alerts }).then(r => r.data),
    fwTestAlerts: () => client.post<{ ok: boolean; to: string[]; items: number }>('/firewall/alerts/test').then(r => r.data),
    fwPushes: (company?: string) => client.get<FwPush[]>('/firewall/pushes', { params: company ? { company } : {} }).then(r => r.data),

    // «בוט טכנאים» (docs/WA_RELAY.md)
    wrGetSettings: () => client.get<WrSettings>('/wa-relay/settings').then(r => r.data),
    wrSaveSettings: (data: WrSettingsIn) => client.put<WrSettings>('/wa-relay/settings', data).then(r => r.data),
    wrClearSecret: (name: 'meta_access_token' | 'meta_app_secret') => client.post<WrSettings>('/wa-relay/settings/clear-secret', { name }).then(r => r.data),
    wrRotateWebhook: () => client.post<WrSettings>('/wa-relay/settings/webhook-token').then(r => r.data),
    wrTechnicians: () => client.get<WrTechnician[]>('/wa-relay/technicians').then(r => r.data),
    wrSaveTechnicians: (list: WrTechnician[]) => client.put<WrTechnician[]>('/wa-relay/technicians', list.map(t => ({
        user_id: t.user_id, display_name: t.display_name, phone: t.phone, active: t.active, available: t.available, order: t.order }))).then(r => r.data),
    wrUsers: () => client.get<WrUser[]>('/wa-relay/users').then(r => r.data),
    wrTestProvider: (settings?: WrSettingsIn) => client.post<WaCheck>('/wa-relay/test/provider', { settings }).then(r => r.data),
    wrMetaSubscribe: (settings?: WrSettingsIn) => client.post<WaCheck>('/wa-relay/test/meta-subscribe', { settings }).then(r => r.data),
    wrTestSend: (to: string, template = false) => client.post<WaCheck>('/wa-relay/test/send', { to, template }).then(r => r.data),
    wrStatus: () => client.get<WrStatusOut>('/wa-relay/status').then(r => r.data),
    wrSessions: (params: { status?: string; q?: string; days?: number; simulated?: boolean; technician_id?: string }) =>
        client.get<WrSession[]>('/wa-relay/sessions', { params }).then(r => r.data),
    wrSession: (id: string) => client.get<WrSessionDetail>(`/wa-relay/sessions/${id}`).then(r => r.data),
    wrEvents: (params: { phone?: string; errors?: boolean; limit?: number }) => client.get<WrEvent[]>('/wa-relay/events', { params }).then(r => r.data),
    wrCloseSession: (id: string) => client.post(`/wa-relay/sessions/${id}/close`).then(r => r.data),
    wrFileUrl: async (sid: string, fid: string) => {
        const r = await client.get(`/wa-relay/sessions/${sid}/files/${fid}`, { responseType: 'blob' });
        return URL.createObjectURL(r.data as Blob);
    },
    wrSimSend: (who: { phone?: string; technician_id?: string }, text?: string, file?: File) => {
        const form = new FormData();
        if (who.phone) form.append('phone', who.phone);
        if (who.technician_id) form.append('technician_id', who.technician_id);
        if (text) form.append('text', text);
        if (file) form.append('file', file);
        return client.post<{ ok: boolean; address: string }>('/wa-relay/simulator/send', form).then(r => r.data);
    },
    wrSimThread: (who: { phone?: string; technician_id?: string }, after = 0) =>
        client.get<{ events: WrEvent[]; pending: number; address: string }>('/wa-relay/simulator/thread', { params: { ...who, after } }).then(r => r.data),
    wrSimReset: () => client.post<{ ok: boolean; closed: number }>('/wa-relay/simulator/reset').then(r => r.data),

    m2pGetSettings: () => client.get<M2pSettings>('/mail2priority/settings').then(r => r.data),
    m2pSaveSettings: (data: M2pSettingsIn) => client.post<M2pSettings>('/mail2priority/settings', data).then(r => r.data),
    m2pUploadAutoreplyFile: (file: File) => {
        const form = new FormData();
        form.append('file', file);
        return client.post<M2pSettings>('/mail2priority/settings/autoreply/attachment', form).then(r => r.data);
    },
    m2pDeleteAutoreplyFile: () => client.delete<M2pSettings>('/mail2priority/settings/autoreply/attachment').then(r => r.data),
    m2pTestAutoreply: (to: string) =>
        client.post<{ status: string; to: string }>('/mail2priority/settings/autoreply/test', { to }).then(r => r.data),
    m2pTestPriority: (data: Record<string, unknown>) => client.post<M2pCheck>('/mail2priority/settings/test/priority', data).then(r => r.data),
    m2pTestImap: (data: Record<string, unknown>) => client.post<M2pCheck>('/mail2priority/settings/test/imap', data).then(r => r.data),
    m2pTestSmtp: (data: Record<string, unknown>) => client.post<M2pCheck>('/mail2priority/settings/test/smtp', data).then(r => r.data),
    m2pHealth: () => client.get<M2pHealth>('/mail2priority/health').then(r => r.data),
    m2pWorkerStatus: () => client.get<M2pWorkerStatus>('/mail2priority/worker/status').then(r => r.data),
    m2pWorkerSchedule: () => client.get<M2pSchedule>('/mail2priority/worker/schedule').then(r => r.data),
    m2pRunWorker: () => client.post<{ message: string; status: 'started' | 'already_running' }>('/mail2priority/worker/run').then(r => r.data),
    m2pPauseScanning: () => client.post<M2pWorkerStatus>('/mail2priority/worker/pause').then(r => r.data),
    m2pResumeScanning: () => client.post<M2pWorkerStatus>('/mail2priority/worker/resume').then(r => r.data),
    m2pResetStats: () => client.post<{ message: string }>('/mail2priority/worker/reset-stats').then(r => r.data),
    m2pEmails: (days = 7) => client.get<M2pEmail[]>('/mail2priority/emails', { params: { days } }).then(r => r.data),
    m2pRetryEmail: (id: number) => client.post<M2pEmail>(`/mail2priority/emails/${id}/retry`).then(r => r.data),
    m2pChooseCustomer: (id: number, custname: string) =>
        client.post<M2pEmail>(`/mail2priority/emails/${id}/choose`, { custname }).then(r => r.data),
    m2pSearchCustomers: (q: string) =>
        client.get<M2pCustomer[]>('/mail2priority/contacts/customers', { params: { q } }).then(r => r.data),
    m2pPreviewContacts: (custname: string, file: File) => {
        const form = new FormData();
        form.append('custname', custname);
        form.append('file', file);
        return client.post<M2pPreview>('/mail2priority/contacts/preview', form).then(r => r.data);
    },
    m2pStartImport: (token: string) =>
        client.post<{ status: string; total: number }>('/mail2priority/contacts/import', { token }).then(r => r.data),
    m2pImportStatus: () => client.get<M2pImportStatus>('/mail2priority/contacts/import/status').then(r => r.data),

    // Domain Settings
    getDomainSettings: () =>
        client.get<DomainSettings>('/domain-settings').then(r => r.data),

    updateDomainSettings: (settings: DomainSettingsUpdate) =>
        client.put<DomainSettings>('/domain-settings', settings).then(r => r.data),

    testDomainSmtp: () =>
        client.post<{ message: string }>('/domain-settings/test-smtp').then(r => r.data),

    // Domain Recipients
    getDomainRecipients: () =>
        client.get<DomainRecipient[]>('/domain-recipients').then(r => r.data),

    createDomainRecipient: (email: string) =>
        client.post<DomainRecipient>('/domain-recipients', { email }).then(r => r.data),

    deleteDomainRecipient: (recipientId: string) =>
        client.delete(`/domain-recipients/${recipientId}`).then(r => r.data),

    toggleDomainRecipient: (recipientId: string) =>
        client.patch<DomainRecipient>(`/domain-recipients/${recipientId}/toggle`).then(r => r.data),

    // Domain integrations (optional external services)
    getDomainIntegrations: () =>
        client.get<IntegrationsListing>('/domain-integrations').then(r => r.data),

    createDomainIntegration: (data: { provider: string; name: string; secret: string; enabled?: boolean; config?: Record<string, boolean> }) =>
        client.post<DomainIntegration>('/domain-integrations', data).then(r => r.data),

    updateDomainIntegration: (id: string, data: { name?: string; secret?: string; enabled?: boolean; config?: Record<string, boolean> }) =>
        client.put<DomainIntegration>(`/domain-integrations/${id}`, data).then(r => r.data),

    deleteDomainIntegration: (id: string) =>
        client.delete(`/domain-integrations/${id}`).then(r => r.data),

    testDomainIntegration: (id: string) =>
        client.post<DomainIntegration>(`/domain-integrations/${id}/test`).then(r => r.data),

    getCloudflareZones: (id: string) =>
        client.get<CloudflareZone[]>(`/domain-integrations/${id}/zones`).then(r => r.data),

    importCloudflareZones: (integrationId: string, zones: string[]) =>
        client.post<{ count: number; skipped: SkippedDomain[] }>('/domain-integrations/import-cloudflare',
            { integration_id: integrationId, zones }).then(r => r.data),

    // Backup & Restore
    getBackupSettings: () =>
        client.get<{ 
            id: number, 
            backup_path: string,
            auto_backup_enabled: boolean,
            auto_backup_day: number,
            auto_backup_hour: number,
        }>('/backup/settings').then(r => r.data),
    updateBackupSettings: (data: { 
        backup_path?: string,
        auto_backup_enabled?: boolean,
        auto_backup_day?: number,
        auto_backup_hour?: number,
    }) =>
        client.put<{ 
            id: number, 
            backup_path: string,
            auto_backup_enabled: boolean,
            auto_backup_day: number,
            auto_backup_hour: number,
        }>('/backup/settings', data).then(r => r.data),

    createBackup: () =>
        client.post<{ task_id: string, message: string }>('/backup/create').then(r => r.data),

    getBackupStatus: (taskId: string) =>
        client.get<{ task_id: string, status: string, result: any }>(`/backup/status/${taskId}`).then(r => r.data),

    listBackups: () =>
        client.get<{ filename: string, size: number, created_at: string }[]>('/backup/list').then(r => r.data),

    exploreDirectory: (path: string = '') =>
        client.get<{ current: string, parent: string, directories: { name: string, path: string }[], is_root: boolean }>(`/backup/explore?path=${encodeURIComponent(path)}`).then(r => r.data),

    restoreBackup: (filename: string) =>
        client.post<{ task_id: string, message: string }>(`/backup/restore/${filename}`).then(r => r.data),
    deleteBackup: (filename: string) =>
        client.delete<{ message: string }>(`/backup/${filename}`).then(r => r.data),

    // Infrastructure Diagrams (draw.io editor)
    getDiagrams: (companyId: string) =>
        client.get<DiagramListItem[]>(`/infra-diagrams/company/${companyId}`).then(r => r.data),
    createDiagram: (data: { name: string; company_id: string; xml?: string }) =>
        client.post<DiagramRecord>('/infra-diagrams/', data).then(r => r.data),
    getDiagram: (diagramId: string) =>
        client.get<DiagramRecord>(`/infra-diagrams/${diagramId}`).then(r => r.data),
    /** Content saves need base_version; 409 = someone else saved in between */
    updateDiagram: (diagramId: string, data: { name?: string; xml?: string; preview_svg?: string; base_version?: number }) =>
        client.put<DiagramSaveResult>(`/infra-diagrams/${diagramId}`, data).then(r => r.data),
    duplicateDiagram: (diagramId: string) =>
        client.post<DiagramRecord>(`/infra-diagrams/${diagramId}/duplicate`).then(r => r.data),
    getDiagramPreview: (diagramId: string) =>
        client.get<Blob>(`/infra-diagrams/${diagramId}/preview.svg`, { responseType: 'blob' }).then(r => r.data),
    getDiagramVersions: (diagramId: string) =>
        client.get<DiagramVersionItem[]>(`/infra-diagrams/${diagramId}/versions`).then(r => r.data),
    getDiagramVersion: (diagramId: string, versionId: string) =>
        client.get<DiagramVersionRecord>(`/infra-diagrams/${diagramId}/versions/${versionId}`).then(r => r.data),
    restoreDiagramVersion: (diagramId: string, versionId: string) =>
        client.post<DiagramSaveResult>(`/infra-diagrams/${diagramId}/versions/${versionId}/restore`).then(r => r.data),
    getDiagramArticles: (diagramId: string) =>
        client.get<LinkedArticle[]>(`/infra-diagrams/${diagramId}/articles`).then(r => r.data),
    linkDiagramArticle: (diagramId: string, articleId: string) =>
        client.post<LinkedArticle[]>(`/infra-diagrams/${diagramId}/articles`, { article_id: articleId }).then(r => r.data),
    unlinkDiagramArticle: (diagramId: string, articleId: string) =>
        client.delete(`/infra-diagrams/${diagramId}/articles/${articleId}`).then(r => r.data),
    getArticleDiagrams: (articleId: string) =>
        client.get<LinkedDiagram[]>(`/infra-diagrams/by-article/${articleId}`).then(r => r.data),
    getDiagramLibrary: () =>
        client.get<DiagramLibrary>('/infra-diagrams/library').then(r => r.data),
    deleteDiagram: (diagramId: string) =>
        client.delete(`/infra-diagrams/${diagramId}`).then(r => r.data),

    // RBAC
    getPermissionCatalog: () =>
        client.get<PermissionCategory[]>('/rbac/catalog').then(r => r.data),
    getGroups: () =>
        client.get<UserGroup[]>('/rbac/groups').then(r => r.data),
    createGroup: (data: { name: string; permissions: Record<string, PermissionLevel> }) =>
        client.post<UserGroup>('/rbac/groups', data).then(r => r.data),
    updateGroup: (id: string, data: { name?: string; permissions?: Record<string, PermissionLevel> }) =>
        client.put<UserGroup>(`/rbac/groups/${id}`, data).then(r => r.data),
    deleteGroup: (id: string) =>
        client.delete(`/rbac/groups/${id}`).then(r => r.data),
    
    // Audit Logs
    getAuditLogs: (params: { limit?: number; offset?: number; status?: number; user_name?: string } = {}) =>
        client.get<AuditLog[]>('/audit-logs', { params }).then(r => r.data),
    cleanupAuditLogs: (days: number) =>
        client.post<{ deleted_count: number }>('/audit/cleanup', null, { params: { days } }).then(r => r.data),

    // «מאגר מידע פנימי» (backend routers/internal_kms.py, docs/INTERNAL_KMS.md)
    getKmsTree: (zone: KmsZone) => client.get<{ folders: KmsFolder[]; articles: KmsArticleShort[] }>('/kms/tree', { params: { zone } }).then(r => r.data),
    getKmsFolders: (zone: KmsZone) => client.get<KmsFolder[]>('/kms/folders', { params: { zone } }).then(r => r.data),
    reorderKmsItems: (zone: KmsZone, data: KBItemOrderUpdate[]) => client.put(`/kms/reorder`, data, { params: { zone } }).then(r => r.data),
    createKmsFolder: (data: { name: string; zone: KmsZone; parent_id?: string | null }) => client.post<KmsFolder>('/kms/folders', data).then(r => r.data),
    updateKmsFolder: (id: string, data: { name?: string; color?: string | null; parent_id?: string | null }) => client.put<KmsFolder>(`/kms/folders/${id}`, data).then(r => r.data),
    deleteKmsFolder: (id: string) => client.delete<{ ok: boolean; trashed: number }>(`/kms/folders/${id}`).then(r => r.data),
    createKmsArticle: (data: KmsArticleIn) => client.post<KmsArticle>('/kms/articles', data).then(r => r.data),
    getKmsArticle: (id: string) => client.get<KmsArticle>(`/kms/articles/${id}`).then(r => r.data),
    updateKmsArticle: (id: string, data: KmsArticleIn) => client.put<KmsArticle>(`/kms/articles/${id}`, data).then(r => r.data),
    deleteKmsArticle: (id: string) => client.delete<{ ok: boolean; trash_days: number }>(`/kms/articles/${id}`).then(r => r.data),
    // params (not string concatenation): '&', '#', '+' in the query used to cut or change it
    searchKmsArticles: (zone: KmsZone | 'all', q: string) => client.get<KmsArticleShort[]>('/kms/search', { params: { zone, q } }).then(r => r.data),
    copyKmsToPersonal: (id: string) => client.post<KmsArticle>(`/kms/articles/${id}/copy-to-personal`).then(r => r.data),
    setKmsFavorite: (id: string, on: boolean) => client.put(`/kms/articles/${id}/favorite`, null, { params: { on } }).then(r => r.data),
    getKmsFavorites: () => client.get<KmsArticleShort[]>('/kms/favorites').then(r => r.data),

    getKmsTrash: (zone: KmsZone) => client.get<KmsArticleShort[]>('/kms/trash', { params: { zone } }).then(r => r.data),
    restoreKmsTrash: (id: string) => client.post<KmsArticle>(`/kms/trash/${id}/restore`).then(r => r.data),
    deleteKmsTrash: (id: string) => client.delete(`/kms/trash/${id}`).then(r => r.data),

    getKmsArticleVersions: (articleId: string) => client.get<KmsVersionItem[]>(`/kms/articles/${articleId}/versions`).then(r => r.data),
    getKmsArticleVersion: (articleId: string, versionId: string) => client.get<KmsVersion>(`/kms/articles/${articleId}/versions/${versionId}`).then(r => r.data),
    restoreKmsArticleVersion: (articleId: string, versionId: string) => client.post<KmsArticle>(`/kms/articles/${articleId}/versions/${versionId}/restore`).then(r => r.data),

    uploadKmsAttachment: (articleId: string, file: File) => {
        const formData = new FormData();
        formData.append('file', file);
        return client.post(`/kms/articles/${articleId}/attachments`, formData).then(r => r.data);
    },
    getKmsAttachments: (articleId: string) => client.get<{ id: string; filename: string; file_size: number; mime_type: string; uploaded_at: string }[]>(`/kms/articles/${articleId}/attachments`).then(r => r.data),
    deleteKmsAttachment: (id: string) => client.delete(`/kms/attachments/${id}`).then(r => r.data),
    downloadKmsAttachment: (id: string) =>
        client.get(`/kms/attachments/${id}/download`, { responseType: 'blob' }).then(r => r.data as Blob),

    getKmsConfirmations: (articleId: string) => client.get<KmsConfirmation[]>(`/kms/articles/${articleId}/confirmations`).then(r => r.data),
    confirmKmsRead: (articleId: string, body: { status: 'confirmed' | 'question'; comment?: string; answers?: number[] } = { status: 'confirmed' }) =>
        client.post<{ ok: boolean; status: string | null; wrong?: number[]; attempts?: number }>(`/kms/articles/${articleId}/confirmations/confirm`, body).then(r => r.data),
    getKmsMyStatus: (articleId: string) => client.get<KmsMyStatus>(`/kms/articles/${articleId}/my-status`).then(r => r.data),
    remindKms: (articleId: string) => client.post<{ ok: boolean; sent: number }>(`/kms/articles/${articleId}/confirmations/remind`).then(r => r.data),
    downloadKmsConfirmationsCsv: (articleId: string) => client.get(`/kms/articles/${articleId}/confirmations.csv`, { responseType: 'blob' }).then(r => r.data as Blob),
    getKmsConfirmationRequests: (mine: boolean) => client.get<KmsConfirmRequestRow[]>('/kms/confirmation-requests', { params: { mine } }).then(r => r.data),
    getKmsMyConfirmations: () => client.get<KmsArticleShort[]>('/kms/my-confirmations').then(r => r.data),
    getKmsAssignableUsers: () => client.get<KmsAssignable[]>('/kms/assignable-users').then(r => r.data),

    requestKmsPromotion: (articleId: string, body: { note?: string; target_folder_id?: string | null; keep_copy: boolean }) =>
        client.post<KmsPromotion>(`/kms/articles/${articleId}/promote`, body).then(r => r.data),
    getKmsPromotions: (state = 'pending') => client.get<KmsPromotion[]>('/kms/promotions', { params: { state } }).then(r => r.data),
    getKmsMyPromotions: () => client.get<KmsPromotion[]>('/kms/promotions/mine').then(r => r.data),
    getKmsCounts: () => client.get<KmsCounts>('/kms/promotions/count').then(r => r.data),
    approveKmsPromotion: (id: string, body: { note?: string; folder_id?: string | null; title?: string }) =>
        client.post<KmsPromotion>(`/kms/promotions/${id}/approve`, body).then(r => r.data),
    rejectKmsPromotion: (id: string, note: string) => client.post<KmsPromotion>(`/kms/promotions/${id}/reject`, { note }).then(r => r.data),
    cancelKmsPromotion: (id: string) => client.delete(`/kms/promotions/${id}`).then(r => r.data),
};
