/** Acronis monitoring (read-only copy, backend routers/acronis_data.py, docs/acronis/README.md) */
export interface AcrDeviceShort {
    resource_id: string; name: string; customer: string; customer_uuid: string | null; unit: string | null; type: string;
    kind: 'machine' | 'vm' | 'mssql' | 'other'; status: string | null; plans: string | null; last_backup: string | null;
    last_success: string | null; next_backup: string | null; online: boolean | null; os: string | null; cyberfit: number | null;
    agent_version: string | null; ip: string | null; storage?: number | null; backups?: number | null;
}
export interface AcrArchive {
    id: string; name: string | null; device: string | null; resource_id: string | null; plan: string | null; type: string | null;
    vault: string | null; vault_id: string | null; storage_type: string | null; size: number | null; original_size: number | null;
    data_size: number | null; backups: number | null; first_backup: string | null; last_backup: string | null;
    last_backup_size: number | null; encrypted: boolean | null; malware: boolean | null; deleted: boolean | null; customer_uuid: string | null;
}
export interface AcrAlert {
    id: string; severity: string | null; category: string | null; type: string | null; title: string | null; description: string | null;
    resource_id: string | null; resource_name: string | null; plan: string | null; created_at: string | null; updated_at: string | null;
    customer_uuid: string | null; customer: string; unit: string | null; raw?: Record<string, unknown>;
}
export interface AcrPolicy { type: string; last_run?: string; last_success_run?: string; next_run?: string; last_run_time?: string; next_run_time?: string }
export interface AcrDeviceFull extends AcrDeviceShort {
    license: string | null; hardware: Record<string, unknown> | null; policies: AcrPolicy[] | null; attributes: Record<string, Record<string, unknown>> | null;
    acr_updated_at: string | null; synced_at: string | null; archives: AcrArchive[]; alerts: AcrAlert[];
}
export interface AcrRecoveryPoint {
    archive_id: string; archive: string | null; plan: string | null; id: string; created: string | null; type: string | null; size: number | null;
    original_size: number | null; deduplicated_size: number | null; notarized: boolean | null; malware: string | null;
    disks: { name: string; size: number; model: string }[];
}
export interface AcrCustomerRow {
    uuid: string; name: string; kind: string; parent_uuid: string | null; path: string | null; enabled: boolean | null; no_access: boolean;
    devices?: number; ok?: number; warning?: number; error?: number; critical?: number; last_success: string | null;
    storage: number | null; alerts_7d: number;
}
export interface AcrCustomer {
    uuid: string; name: string; kind: string; path: string | null; enabled: boolean | null; info: Record<string, unknown> | null;
    consoles?: { connection_id: number; name: string; url: string; datacenter: string }[];
    units: { uuid: string; name: string; enabled: boolean | null }[];
    usages: { tenant_uuid: string; name: string; usage_name: string | null; type: string | null; edition: string | null; value: number | null; unit: string | null; quota: number | null }[];
    vaults: { id: string; name: string | null; storage_type: string | null; archives: number | null; backups: number | null; occupied: number | null;
              backed_up: number | null; original: number | null; last_backup: string | null; status: string | null; unit: string | null }[];
}
export interface AcrOverview {
    customers: number; partners: number; devices: number; workloads: number; by_status: Record<string, number>; stale_days: number;
    stale: number; offline: number; unprotected: number; storage_by_type: Record<string, number>; archives: number; backups: number;
    archive_size: number; alerts_24h: Record<string, number>; top_storage: { customer_uuid: string; customer: string; size: number }[];
    problem_customers: { customer_uuid: string; customer: string; critical: number; error: number; warning: number }[];
    worst_devices: AcrDeviceShort[]; last_sync: { at: string | null; status: string } | null; status_labels: Record<string, string>;
}
export interface AcrSyncRun { id: number; connection?: string | null; started_at: string | null; finished_at: string | null; status: string; trigger: string | null;
    counts: Record<string, number> | null; errors: { step: string; error: string }[] | null; log: string | null }
export interface AcrReportColumn { key: string; label: string; kind: 'text' | 'dt' | 'days' | 'bytes' | 'int' | 'bool' | 'pct' | 'num' }
export interface AcrReportConfig {
    level: 'device' | 'archive' | 'customer' | 'usage' | 'alert' | 'plan'; customers: string[]; device_types: string[];
    filters: { status?: string[]; no_success_days?: number | null; online?: string; plan?: string; os?: string; has_plan?: string;
               storage_types?: string[]; min_size_gb?: number | null; max_size_gb?: number | null; encrypted?: string; q?: string;
               no_next?: boolean; min_cyberfit?: number | null; period_days?: number; severity?: string[]; category?: string; only_problems?: boolean };
    columns: string[]; group_by: 'none' | 'customer'; sort: { by: string; dir: 'asc' | 'desc' };
}
export interface AcrReport { level: string; columns: AcrReportColumn[]; rows: Record<string, unknown>[]; totals: Record<string, number>;
    count: number; generated_at: string; group_by: string;
    summary: { label: string; value: number; kind: string; tone?: 'error' | 'warning' | 'success' | null }[] }
export interface AcrSchedule {
    enabled: boolean; frequency: 'daily' | 'weekly' | 'monthly'; weekday: number; monthday: number; hour: number; recipients: string;
    format: 'xlsx' | 'csv'; title?: string | null; last_sent_at?: string | null; last_status?: string | null; last_error?: string | null;
}

/** Acronis billing (backend routers/acronis_billing.py, docs/acronis/BILLING.md) */
export interface AcrUsageConfig {
    from: string; to: string; calc: 'last' | 'max' | 'avg'; level: 'partner' | 'customer' | 'all'; layout: 'pivot' | 'rows';
    combine_locations: boolean; hide_zero: boolean; total_column: boolean; metrics: string[]; tenants: string[]; sources?: string[];
    /** columns of Acronis's own report: storage_type (Location) | unit | period_begin | quota | production | trial | total */
    extra_columns?: string[];
}
/** `skus` — the SKUs Acronis's report gives the metric in the period, per edition, with our cost; `billed` — one of them has a price */
export interface AcrMetricSku { sku: string; edition: string; name: string | null; price: number | null }
export interface AcrUsageMetric { metric: string; unit: string | null; tenants: number; default: boolean; billed?: boolean; skus?: AcrMetricSku[] }
export interface AcrUsageAvailable {
    metrics: AcrUsageMetric[]; tenants: { path: string; name: string; kind: string | null; partner: string | null }[];
    coverage: { source: string; days: number; first: string; last: string }[]; price_tier?: string | null;
}
/** a partner's amount is the sum of its end customers' lines (as Acronis invoices) — `parts` */
export interface AcrUsagePart { name: string; edition: string; sku: string | null; qty: number; amount: number }
export interface AcrUsageExtra {
    storage_type: string | null; period_begin: string | null; quota: number | null; production: number; trial: number;
    sku?: string | null; price?: number | null; amount?: number | null; sale_price?: number | null; sale_amount?: number | null; parts?: AcrUsagePart[] | null;
}
/** `nested` — a customer below a partner of the report (or our own account beside other rows): not counted in the totals */
export interface AcrUsageRow { tenant: string; path: string; kind: string | null; partner: string | null; values: Record<string, number>; total_gb: number | null; extra?: Record<string, AcrUsageExtra>; nested?: boolean }
export interface AcrUsageDetail extends Partial<AcrUsageExtra> { tenant: string; path: string; kind: string | null; partner: string | null; metric: string; edition: string; location: string | null; unit: string | null; value: number; days: number; first_day: string; last_day: string; nested?: boolean }
export interface AcrUsageReport {
    config: AcrUsageConfig; columns: { metric: string; unit: string; location: string | null }[]; rows: AcrUsageRow[]; detail: AcrUsageDetail[];
    totals: Record<string, number>; grand_total_gb: number; available: AcrUsageAvailable;
    no_data: boolean; missing: { month: string; connection_id: number; connection: string }[];
    money?: { amount?: number | null; sale_amount?: number | null }; price_tier?: string | null; price_list?: { month: string; filename: string | null } | null;
    money_totals?: Record<string, { amount?: number | null; sale_amount?: number | null }>; sale_list?: { month: string; filename: string | null } | null;
}
/** what «חיוב ושימוש» stands on (GET /acronis/billing/status) */
export interface AcrBillingStatus {
    month: string; reports: { connection_id: number; connection: string; last: string | null; last_end: string | null; has_month: boolean }[];
    invoice: { date: string | null; filename: string; rows: number; for_month: boolean } | null;
    tier: string | null; cost_list: { month: string; filename: string | null } | null; sale_list: { month: string; filename: string | null } | null; finance: boolean;
}
export interface AcrAutoFetch { connection_id: number; connection: string; enabled: boolean; shift_saturday: boolean; mode: 'prev_month' | 'month_end'; usable: boolean }
export interface AcrBillingImport { id: number; kind: 'usage' | 'invoice'; filename: string; account: string | null; period_day: string | null; rows: number; uploaded_by: string | null; uploaded_at: string | null }
export interface AcrSkuRow { sku: string; description: string; unit_type: string | null; price: number | null; dc: string | null; last_invoice: string | null; lines: number; note: string | null }
export interface AcrInvoiceView {
    id: number; filename: string; invoice_date: string | null; total: number;
    customers: { customer: string; total: number; lines: { sku: string; description: string; quantity: number; unit_type: string | null; price: number | null; total: number; dc: string | null }[] }[];
}
export interface AcrRemoteReportRow {
    id: number; connection: string | null; period_start: string; period_end: string; status: 'queued' | 'creating' | 'waiting' | 'imported' | 'error';
    error: string | null; rows: number | null; report_id: string | null; requested_by: string | null; updated_at: string | null;
}

// tariffs and invoices to partners (services/acronis/invoicing.py)
export interface AcrTariffLine { metric: string; label: string; unit_price: number; free_units: number; min_charge: number; enabled: boolean }
export interface AcrTariffSettings {
    currency: 'ILS' | 'USD' | 'EUR'; vat_mode: 'add' | 'included' | 'none'; vat_percent: number; calc: 'last' | 'max' | 'avg';
    qty_rounding: 'none' | 'up_1' | 'nearest_1' | 'down_1' | 'up_10' | 'up_100'; money_rounding: 'cents' | 'whole' | 'whole_up';
    discount_percent: number; minimum_total: number; show_zero_lines: boolean; notes: string; cost_rate: number | null;
    lines: AcrTariffLine[]; fixed: { label: string; amount: number; enabled: boolean }[];
}
export interface AcrTariff { id: number; name: string; settings: AcrTariffSettings; is_default: boolean; updated_by: string | null; updated_at: string | null }
export interface AcrPlanRow {
    path: string; name: string; kind: string | null; source: string; currency: string;
    plan: { id: number; tariff_id: number | null; custom: AcrTariffSettings | null; enabled: boolean; bill_to: string | null; notes: string | null } | null;
}
export interface AcrInvLine {
    id: string; metric: string; label: string; qty: number; unit: string; free_units: number; unit_price: number; min_charge: number;
    manual_amount: number | null; enabled: boolean; billable?: number; amount: number; note?: string; found?: boolean;
}
export interface AcrInvData {
    settings: AcrTariffSettings; lines: AcrInvLine[]; fixed: { id: string; label: string; amount: number; enabled: boolean }[];
    subtotal: number; discount: number; minimum_topup: number; net: number; vat: number; total: number;
    cost: { usd: number; lines: number; in_currency: number | null; margin: number | null } | null;
    source?: string; bill_to?: string; plan_notes?: string; has_usage?: boolean;
}
export interface AcrInvoiceRow {
    id?: number; tenant_path: string; tenant_name: string; period_from: string; period_to: string; currency: string;
    net: number; vat: number; total: number; status?: 'draft' | 'approved' | 'sent' | 'cancelled'; notes?: string | null; data: AcrInvData;
    created_by?: string | null; updated_at?: string | null;
}

// finance: cost / revenue / profit per customer and partner (services/acronis/finance.py, docs/acronis/FINANCE.md)
export interface AcrTier { key: string; label: string; threshold: number | null }
export interface AcrFinanceSettings { tier: string | null; no_backup_days: number }
export interface AcrPriceRow {
    sku: string; name: string; category: string | null; model: string | null; dc_group: string | null; prices: Record<string, number>;
    cost: number | null; sale_price: number | null; sale_source: 'file' | 'manual' | null; margin: number | null; in_cost_list: boolean;
    invoice_price: number | null; unit_type: string | null; dc: string | null; last_invoice: string | null; note: string | null; in_use: boolean;
}
export interface AcrPriceVersion { id: number; kind: 'cost' | 'sale'; month: string; filename: string | null; rows: number; uploaded_by: string | null; uploaded_at: string | null }
export interface AcrPriceTable { tier: string | null; tiers: AcrTier[]; settings: AcrFinanceSettings; rows: AcrPriceRow[]; versions: AcrPriceVersion[] }
export interface AcrPricePreview {
    kind: 'cost' | 'sale'; month: string; rows: number; tiers: AcrTier[]; unchanged: number; conflicts: number; replaces: boolean; current: boolean;
    new: { sku: string; name: string; price?: number; prices?: Record<string, number> }[];
    changed: { sku: string; name: string; old: number | Record<string, number>; new: number | Record<string, number> }[];
    missing: { sku: string; name: string | null }[];
    /** the month's invoice on the first sheet of Acronis's price file — loaded together with the price list */
    invoice?: { rows: number; date: string | null; total: number } | null;
}
export interface AcrFinUsage { counts: Record<string, number>; workloads: number; cloud_gb: number; class2_gb: number; local_gb: number }
export interface AcrFinRow {
    name: string; uuid: string | null; kind: string | null; path: string | null; cost: number; cost_estimate: number; cost_invoice: number | null;
    revenue: number; profit: number; margin: number | null; missing_cost: string[]; missing_sale: string[]; usage: AcrFinUsage;
    profit_per_workload: number | null; cost_per_gb: number | null; model: 'WL' | 'GB' | 'mixed' | null; best_model: 'WL' | 'GB' | null;
    model_gain: number; no_backup: number; no_backup_cost: number; company?: { id: string; name: string | null } | null;
    end_customers: number; invoice_diff?: number;
}
export interface AcrNoBackupDevice { name: string; license: string; kind: string; sku: string | null; cost: number | null; last_success: string | null; resource_id: string; customer?: string }
/** a line where the fetched report and Acronis's invoice differ */
export interface AcrReconcileLine {
    top?: string; customer: string; sku: string; name: string; kind: 'only_report' | 'only_invoice' | 'qty' | 'price';
    report_qty: number | null; invoice_qty: number | null; price: number | null; invoice_price: number | null;
    report_cost: number | null; invoice_cost: number | null; diff: number;
}
export interface AcrReconcile { estimate: number; invoice: number; diff: number; lines: AcrReconcileLine[] }
export interface AcrFinSku {
    sku: string; name: string; qty: number; cost: number; revenue: number; profit: number; customers: number; cost_price: number | null; sale_price: number | null;
    billed: boolean; missing_cost: boolean; missing_sale: boolean;
}
export interface AcrFinTotals { cost: number; cost_estimate: number; revenue: number; profit: number; margin: number | null; no_backup: number; no_backup_cost: number; model_gain: number }
export interface AcrCommitment {
    tier: string; label: string; threshold: number | null; spend: number; below_threshold: boolean;
    next: { tier: string; label: string; threshold: number; gap: number; progress: number | null; saving: number } | null;
    at?: { tier: string; label: string; threshold: number | null; cost: number }[];
}
export interface AcrFinOverview {
    month: string; source: 'report' | 'invoice' | 'api' | 'none'; sources: { report: boolean; invoice: boolean; api: boolean }; invoiced: boolean;
    pricing: { tier: string | null; tiers: AcrTier[]; cost_list: { month: string; filename: string | null } | null; sale_list: { month: string; filename: string | null } | null };
    settings: AcrFinanceSettings; totals: AcrFinTotals; commitment: AcrCommitment | null; missing_prices: string[]; rows: AcrFinRow[];
    forecast?: AcrFinTotals | null;
    by_sku: AcrFinSku[]; no_backup_devices: AcrNoBackupDevice[]; reconcile: AcrReconcile | null;
}
export interface AcrFinLine {
    sku: string; name: string; qty: number; cost_price: number | null; cost: number | null; cost_estimate: number | null; cost_invoice: number | null;
    sale_price: number | null; revenue: number | null; profit: number | null; priced: boolean; billed: boolean; only_invoice: boolean;
}
export interface AcrModelSide {
    lines: { label: string; sku: string | null; qty: number; cost_price: number | null; sale_price: number | null; cost: number | null; revenue: number | null; free?: boolean }[];
    cost: number; revenue: number; profit: number; missing: string[];
}
export interface AcrFinDetail extends AcrFinRow {
    source: string; lines: AcrFinLine[];
    comparison: { current: 'WL' | 'GB' | 'mixed' | null; WL: AcrModelSide; GB: AcrModelSide; cheaper: 'WL' | 'GB'; saving: number; more_profit: 'WL' | 'GB'; customer_cheaper: 'WL' | 'GB'; solution_based: boolean } | null;
    devices_no_backup: AcrNoBackupDevice[]; reconcile: AcrReconcile | null;
    /** a partner's end customers with what Acronis invoices for each */
    customers: { name: string; cost: number; lines: { sku: string; name: string; qty: number; price: number | null; cost: number | null }[] }[];
    usage_lines: { metric: string; edition: string; sku: string | null; qty: number; billed: boolean }[];
    history: { month: string; source: string; cost: number; revenue: number; profit: number; cloud_gb: number; class2_gb: number; local_gb: number; workloads: number }[];
    forecast: { slope_gb_per_month: number; from_month: string; to_month: string; points: number; class2_gb: Record<string, number>; base_gb: number; cost_per_gb: number | null; sale_per_gb: number | null; extra_cost: Record<string, number | null> } | null;
}
