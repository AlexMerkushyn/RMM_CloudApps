/** C-Data — Microsoft licences (backend routers/cdata.py, docs/cdata/README.md). */

export interface CdSyncEntry { at: string; ok: boolean; counts: Record<string, number | boolean>; trigger: string; error: string | null }
export type CdLastSync = Partial<Record<'customers' | 'invoices' | 'catalog', CdSyncEntry>>;

export interface CdAlertsCfg {
    enabled: boolean;
    recipients: string;
    renewal_days: number[];
    renewal_monthly: boolean;
    refund_window: boolean;
    failed_provisioning: boolean;
    credit_percent: number;
    price_protection_days: number;
    outside_changes: boolean;
    unused_licences: boolean;
}
export interface CdOptions { customers_minutes: number; invoices_hours: number; catalog_hours: number; history_months: number; activity_days: number; alerts: CdAlertsCfg }

/** what a product includes (Microsoft's licensing list — services/cdata/plans.py) */
export interface CdPlans {
    found: boolean; loaded: boolean; asked: string; note?: string | null; product?: string; string_ids?: string[];
    key?: { he: string; en: string }[]; other?: string[]; count?: number; fetched_at?: string;
}

/** «יומן פעולות»: everything done in the module and by whom (services/cdata/activity.py) */
export interface CdActivityRow {
    id: number; at: string; user_name: string | null; ip: string | null; category: string; action: string; target: string | null; detail: string | null;
    status: number | null; duration_ms: number | null;
}
export interface CdActivityList { items: CdActivityRow[]; counts: Record<string, number>; users: { name: string; count: number }[]; failed: number; categories: Record<string, string> }

export interface CdSettings {
    base_url: string | null;
    username: string | null;
    password_set: boolean;
    sync_enabled: boolean;
    writes_enabled: boolean;
    writes_changed_at: string | null;
    writes_changed_by: string | null;
    options: CdOptions;
    reseller_id: number | null;
    reseller_name: string | null;
    last_check_at: string | null;
    last_check_ok: boolean | null;
    last_error: string | null;
    last_sync: CdLastSync;
    updated_at: string | null;
    updated_by: string | null;
    configured: boolean;
}
export interface CdSettingsIn { base_url: string; username: string; password?: string; sync_enabled: boolean; options: CdOptions }

export interface CdRequestRow {
    id: number; method: string; write: boolean; status: number | null; duration_ms: number | null; size: number | null; error: string | null;
    source: string | null; user_name: string | null; created_at: string;
}

export type CdAlertKind = 'renewal' | 'refund' | 'provisioning' | 'credit' | 'protection' | 'outside' | 'unused';
export interface CdAlert { kind: CdAlertKind; key: string; severity: 'warn' | 'error'; title: string; text: string; account_id?: number | null; customer_id?: number; change_id?: number }

/** one difference between two reads of the account (services/cdata/changes.py) */
export interface CdChangeItem { field: string; old: unknown; new: unknown; how: 'portal' | 'outside' | 'auto'; operation?: number }
export interface CdChange {
    id: number; at: string; entity: 'subscription' | 'customer'; account_id: number; customer_id: number | null; name: string | null; customer_name: string | null;
    event: 'new' | 'changed' | 'removed' | 'returned'; changes: CdChangeItem[]; source: 'portal' | 'outside' | 'auto'; operation_id: number | null;
    detected_by: 'sync' | 'operation'; text: string; reviewed_at: string | null; reviewed_by: string | null; review_note: string | null;
}
export interface CdChangesList { items: CdChange[]; counts: Partial<Record<CdChange['source'], number>>; unreviewed: number }

/** when the C-Data quantity can go down (reconcile.reduce_hint) */
export interface CdReduce { when: 'refund' | 'month' | 'renewal'; date: string; account_id: number; text: string }
export interface CdSaving { licences: number; currency: string | null; unit_price: number | null; monthly: number | null; monthly_cost: number | null; reduce: CdReduce | null }
export interface CdUnusedRow extends CdSaving {
    company_id: string; company: string | null; customer_id: number; sku_id: string; name: string | null; free: number; in_tenant: number | null;
    assigned: number | null; cdata: number; other_sources: number | null;
}
export interface CdUnused { companies: number; linked: number; rows: CdUnusedRow[]; licences: number; monthly: number; currency: string }

export interface CdOverview {
    configured: boolean;
    writes_enabled: boolean;
    reseller: string | null;
    last_sync: CdLastSync;
    totals: { customers: number; linked: number; subscriptions: number; licences: number; tenants: number; currency: string;
        monthly_sales: number | null; monthly_cost: number | null; monthly_margin: number | null };
    invoices: Record<'closed' | 'preview', { period: string | null; cost: number | null; sales: number | null; customers: number }>;
    alerts: CdAlert[];
    alert_counts: Partial<Record<CdAlertKind, number>>;
    top_products: { name: string; quantity: number; subscriptions: number }[];
    unused: CdUnused;
}

export interface CdSuggestion { company_id: string; company: string | null; confidence: 'high' | 'medium' | 'low'; reason: string }
export interface CdCredit { HasCreditLimit?: boolean; Limit?: number; RemainingCreditLimit?: number; Currency?: string; IsBlocked?: boolean; [k: string]: unknown }

export interface CdCustomerRow {
    account_id: number; name: string; vat_id: string | null; numeric_id: string | null; domains: string[]; tenant_id: string | null;
    state: string | null; email: string | null; city: string | null; currency: string | null; removed_at: string | null;
    subscriptions: number; licences: number; monthly_sales: number | null; credit: CdCredit;
    company_id: string | null; company: string | null; suggestion: CdSuggestion | null;
}

export interface CdSub {
    account_id: number; customer_id: number; customer?: string | null; service_name: string; display_name: string | null; vendor: string | null;
    kind: 'tenant' | 'licence' | 'addon' | 'other'; state: string | null; provisioning: string | null; error: string | null;
    quantity: number | null; billing_type: string | null; offer_id: string | null; tenant_id: string | null; dependency_id: number | null;
    billing_start: string | null; contract_end: string | null; price_protection_end: string | null; grace_end: string | null;
    full_refund_end: string | null; scheduled_termination: string | null; end_action: string | null; commitment_months: number | null;
    currency: string | null; unit_cost: number | null; unit_price: number | null; unit_msrp: number | null; monthly_margin: number | null;
    removed_at: string | null; synced_at: string | null;
}

/** a field of a C-Data form (GetFieldsForService, custom actions, renew / upgrade) */
export interface CdField {
    Name: string; DisplayName?: string; DisplayTemplate?: string; DisplayType?: string; Type?: string; Hint?: string;
    EnumMembers?: { DisplayName?: string; Value: unknown; Hint?: string }[]; AllowedValues?: { DisplayName?: string; Value: unknown; Hint?: string }[];
    DefaultValue?: unknown; Value?: unknown; DisplayValue?: string; Validator?: string; MinValue?: number; MaxValue?: number;
    IsList?: boolean; IsRemoteDatasource?: boolean; IsRemoteValidation?: boolean; CustomProperties?: Record<string, unknown>;
}
export interface CdAction { ActionName: string; ActionDisplayName?: string; ServiceName?: string; Fields?: CdField[] }
export interface CdDealItem { PriceableItemId: number; BasePrice?: number; Currency?: string; Discount?: number; CustomCharge?: number; [k: string]: unknown }
export interface CdDeal { ChargeStreamId: number; IsCustomCharge?: boolean; LinkToPriceProtection?: boolean; ValidUntil?: string; Comments?: string;
    MarketplaceName?: string; DiscountItems?: CdDealItem[]; [k: string]: unknown }

export interface CdOperationRow {
    id: number; kind: string; label: string; method: string; target_id: number | null; customer_id: number | null; summary: string; reason: string;
    status: 'pending' | 'done' | 'failed' | 'refused'; error: string | null; user_name: string | null; created_at: string; finished_at: string | null;
    request?: unknown; response?: unknown;
}

export interface CdSubFull extends CdSub {
    fields: Record<string, unknown>;
    priceable_items: Record<string, unknown>[];
    extra: Record<string, unknown>;
    operations: CdOperationRow[];
    changes: CdChange[];
    actions?: CdAction[]; actions_error?: string;
    renew?: { Fields?: CdField[]; RequiresPurchaseOrderCommitment?: boolean }; renew_error?: string;
    upgrades?: { UpgradeProducts?: { ProductName: string; DisplayName?: string; ExistingTargetAccounts?: { AccountId: number; DisplayName?: string }[] }[] }; upgrades_error?: string;
    special_deal?: CdDeal[] | CdDeal; special_deal_error?: string;
    addons?: Record<string, unknown>[]; addons_error?: string;
    dependencies?: Record<string, unknown>[]; dependencies_error?: string;
}

export interface CdInvoiceShort { period: string; kind: string; invoice_number: string | null; cost: number | null; sales: number | null; currency: string | null; lines: number | Record<string, unknown>[] }
export interface CdCustomerFull {
    account_id: number; name: string; card: Record<string, unknown>; credit: CdCredit | null; tenant_id: string | null; domains: string[];
    company_id: string | null; company: string | null; linked_by: string | null; subscriptions: CdSub[]; invoices: CdInvoiceShort[];
    changes: CdChange[];
}
export interface CdCustomerLive {
    users?: Record<string, unknown>[]; users_error?: string;
    departments?: Record<string, unknown>[]; departments_error?: string;
    credit?: CdCredit; credit_error?: string;
}

export interface CdInvoicePeriod { period: string; kind: 'closed' | 'preview'; customers: number; cost: number | null; sales: number | null }
export interface CdInvoiceRow {
    id: number; period: string; kind: string; customer_id: number; customer: string | null; invoice_number: string | null; currency: string | null;
    cost: number | null; sales: number | null; lines: Record<string, unknown>[];
}

export interface CdCharge { PriceableItemId?: number; Name?: string; PurchasePrice?: number; SuggestedRetailPrice?: number; CustomPrice?: number | null;
    PreviousCustomPrice?: number | null; Currency?: string; ChargeType?: string; BillingPeriod?: string; [k: string]: unknown }
export interface CdCatalogRow { id: number; marketplace_id: number; product_name: string; display_name: string | null; vendor: string | null; status: string | null; charges: CdCharge[] }
export interface CdMarketplace { Id: number; Name: string; [k: string]: unknown }

export interface CdProduct { product_name: string; display_name: string | null; owner: string | null; tc_accepted: boolean | null;
    billing: Record<string, unknown>[]; dependencies: Record<string, unknown>[]; description: string }
export interface CdForm { ParentAccountId?: number; ServiceName?: string; Fields?: CdField[]; RequiresPurchaseOrderCommitment?: boolean }

export interface CdReportDef { Name: string; DisplayName?: string; Description?: string; Parameters?: { Name: string; DisplayName?: string; Type?: string; DefaultValue?: unknown; IsMandatory?: boolean }[]; [k: string]: unknown }
export interface CdReportResult { columns: string[]; rows: unknown[][] }

export interface CdPreview {
    kind: string; label: string; summary: string; cost: string | null; warnings: string[]; confirm: { type: 'check' } | { type: 'text'; value: string };
    method: string; writes_enabled: boolean;
}
export interface CdOpResult { id: number; status: 'done' | 'failed'; error?: string | null; summary: string; response?: unknown }

export interface CdReconcileSku {
    sku_id: string; part_number: string | null; name: string | null; cdata: number; in_tenant: number | null; assigned: number | null; free: number | null;
    other_sources: number | null; state: 'unused' | 'over' | 'ok'; saving: CdSaving | null;
    subscriptions: (CdReconcileSub & { m365_total: number | null; m365_status: string | null; match: 'id' | 'date' | 'quantity'; match_label: string })[];
}
export interface CdReconcileSub { account_id: number; name: string | null; quantity: number | null; billing_type: string | null; contract_end: string | null; unit_price: number | null; currency: string | null }
export interface CdCompanyView {
    linked: boolean; account_id?: number; name?: string | null; tenant_id?: string | null; credit?: CdCredit; subscriptions?: CdSub[];
    invoices?: (CdInvoiceShort & { lines: Record<string, unknown>[] })[];
    reconcile?: { linked: boolean; m365: boolean; skus: CdReconcileSku[]; unmatched: CdReconcileSub[]; ok: boolean };
    alerts?: CdAlert[];
}
