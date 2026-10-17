/** «דף הבית» of a company (backend services/portfolio_home.py, routers/portfolio_home.py, docs/PORTFOLIO_HOME.md). */
export type HomeFieldType = 'text' | 'multiline' | 'phone' | 'email' | 'url' | 'ip' | 'yesno' | 'date' | 'number' | 'priority';
export interface HomeField { id: string; label: string; value: string; type: HomeFieldType }
export interface HomeContact { id: string; name: string; role: string; phone: string; email: string; note: string }
export interface HomeSection {
    id: string; title: string; kind: 'fields' | 'contacts' | 'text'; width: 'quarter' | 'third' | 'half' | 'full';
    fields?: HomeField[]; contacts?: HomeContact[]; text?: string;
}
export interface HomeWidgets { stats: boolean; acronis: boolean; m365: boolean; kb: boolean; notes: boolean; hide_empty: boolean }
/** What the auto-fill (backend services/home_autofill.py) wrote into a field: shown while the value is still that one */
export interface HomeAuto { by: Partial<Record<'m365' | 'ad', string>>; value: string; at: string }
export interface HomeData { version: 2; about: string; tags: string[]; sections: HomeSection[]; widgets: HomeWidgets; auto?: Record<string, HomeAuto> }
export interface AutofillResult { filled: number; updated: number; kept: number; sources: ('m365' | 'ad')[]; data: HomeData | null }

export interface HomeKbItem { id: string; title: string; changed_at: string | null }
export interface HomeAcronis {
    linked: boolean; tenant_uuid?: string; name?: string | null; no_access?: boolean; devices?: number; ok?: number; warning?: number;
    problems?: number; no_plan?: number; last_success?: string | null; storage?: number; alerts_7d?: number;
}
export interface HomePage {
    company: { id: string; name: string; is_active: boolean; created_at: string | null; parent: { id: string; name: string } | null; children: { id: string; name: string }[]; descendants: number };
    data: HomeData | null;           // null: no portfolio.home read (notes only)
    from_template: boolean;          // the page was never saved — the data is the template
    stats: { employees?: number; articles?: number; topologies?: number; diagrams?: number; notes?: number };
    kb: { pinned: HomeKbItem[]; recent: HomeKbItem[]; procedures?: HomeKbItem[] } | null;   // procedures: «נהלי החברה»
    acronis: HomeAcronis | null;     // null: no acronis.view or the module is off
    m365: HomeM365 | null;           // null: no m365.view or the module is off
    autofill?: ('m365' | 'ad')[];    // sources that can fill the page now (portfolio.home write only)
    /** the company's domains in «מעקב דומיינים» (domains / portfolio.domains + the module on) — shown in the «דומיין» field */
    domains?: HomeDomain[];
    domains_page?: 'full' | 'portfolio';
}
export interface HomeDomain {
    id: string; url: string; ssl_expiry: string | null; domain_expiry: string | null; ssl_status: string | null; health: string | null;
    muted: string[];     // expiry e-mails stopped on purpose («ביטול התראה») until a renewal
}
export interface HomeM365 {
    connected: boolean; status?: string; name?: string | null; domain?: string | null; last_sync_at?: string | null; people?: number; enabled?: number;
    mfa_missing?: number; admins_no_mfa?: number; licenses_total?: number; licenses_used?: number; licenses_free?: number; expiring_30?: number;
    next_renewal?: string | null;
}

/** A named template (backend portfolio_home_templates; structure only) */
export interface HomeTemplate {
    id: number; name: string; is_default: boolean; data: HomeData; sections: number; fields: number;
    updated_at: string | null; updated_by: string | null;
}
export interface ApplyResult { companies: number; kept: number; added: number; removed: number; template: string; data: HomeData }
