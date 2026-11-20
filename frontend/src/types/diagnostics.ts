/** «ניהול» → «אבחון מערכת» (backend services/diagnostics.py) */
export interface DiagWarning { key: string; level: 'warn' | 'error'; title: string; detail: string }
export interface DiagError { error: string }
export interface DiagServer {
    hostname: string; os: string; kernel: string; python: string; version: string; uptime_s: number; time_utc: string;
    cpu: { count: number; load: number[]; load_pct: number; usage: number | null };
    memory: { total_h: string; available_h: string; used_pct: number | null; swap_total_h: string; swap_used_pct: number | null };
}
export interface DiagService { unit: string; label: string; state: string; sub?: string; since?: string | null; restarts?: number | null; memory_h?: string | null }
export interface DiagDisk { label: string; path: string; total_h: string; free_h: string; used_pct: number | null; inodes_pct: number | null }
export interface DiagDatabase {
    version: string; latency_ms: number; size_h: string; connections: Record<string, number>; connections_total: number; max_connections: number;
    cache_hit_pct: number | null; deadlocks: number; started_at: string | null; longest_query_s: number; idle_in_tx: number;
    tables: { name: string; size_h: string; rows: number; dead: number }[];
    migration: { current: string[]; heads: string[]; ok: boolean | null; error?: string };
    extensions?: { name: string; version: string }[];
}
export interface DiagRedis { version: string; latency_ms: number; used_memory_h: string; clients: number; uptime_s: number; keys: number; celery_queue: number; evicted: number }
export interface DiagApp {
    backup: { path: string; count: number; size_h: string; last_at: string | null; last_size_h: string | null; auto: boolean };
    tls: { not_after: string; days: number; https: boolean } | null;
    logins_24h: { ok: number; failed: number; locked: number }; users: number; beat_file_age_s: number | null;
}
export interface DiagSummary {
    at: string; server: DiagServer | DiagError; services: DiagService[]; processes: Record<string, { rss_h: string; count: number }> | DiagError;
    database: DiagDatabase | DiagError; redis: DiagRedis | DiagError; app: DiagApp | DiagError; disks: DiagDisk[]; warnings: DiagWarning[];
}
export interface DiagCheck { key: string; label: string; status: 'ok' | 'warn' | 'error'; detail: string; ms: number | null }
export interface DiagFull { at: string; duration_ms: number; counts: Record<string, number>; checks: DiagCheck[] }
