/** «דף הבית» of a company (backend services/portfolio_home.py, routers/portfolio_home.py, docs/PORTFOLIO_HOME.md). */
export type HomeFieldType = 'text' | 'multiline' | 'phone' | 'email' | 'url' | 'ip' | 'yesno' | 'date' | 'number';
export interface HomeField { id: string; label: string; value: string; type: HomeFieldType }
export interface HomeContact { id: string; name: string; role: string; phone: string; email: string; note: string }
export interface HomeSection {
    id: string; title: string; kind: 'fields' | 'contacts' | 'text'; width: 'third' | 'half' | 'full';
    fields?: HomeField[]; contacts?: HomeContact[]; text?: string;
}
export interface HomeWidgets { stats: boolean; acronis: boolean; kb: boolean; notes: boolean; hide_empty: boolean }
export interface HomeData { version: 2; about: string; tags: string[]; sections: HomeSection[]; widgets: HomeWidgets }

export interface HomeKbItem { id: string; title: string; changed_at: string | null }
export interface HomeAcronis {
    linked: boolean; tenant_uuid?: string; name?: string | null; no_access?: boolean; devices?: number; ok?: number; warning?: number;
    problems?: number; no_plan?: number; last_success?: string | null; storage?: number; alerts_7d?: number;
}
export interface HomePage {
    company: { id: string; name: string; is_active: boolean; created_at: string | null; parent: { id: string; name: string } | null; children: { id: string; name: string }[] };
    data: HomeData | null;           // null: no portfolio.home read (notes only)
    from_template: boolean;          // the page was never saved — the data is the template
    stats: { employees?: number; articles?: number; topologies?: number; diagrams?: number; notes?: number };
    kb: { pinned: HomeKbItem[]; recent: HomeKbItem[] } | null;
    acronis: HomeAcronis | null;     // null: no acronis.view or the module is off
}
