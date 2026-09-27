/**
 * Technical context for feedback reports: recent JS errors, failed API calls and visited pages,
 * collected in memory only (nothing is sent until the user submits a report and keeps the
 * "attach technical data" option on). Installed once from main.tsx.
 */
import type { AxiosError, AxiosInstance } from 'axios';

interface ErrorEntry { time: string; message: string; source?: string }
interface ApiErrorEntry { time: string; method: string; url: string; status: number | string; detail?: string }
interface PageEntry { time: string; path: string }

const MAX = 25;
const errors: ErrorEntry[] = [];
const apiErrors: ApiErrorEntry[] = [];
const pages: PageEntry[] = [];
let installed = false;

const push = <T,>(list: T[], item: T) => {
    list.push(item);
    if (list.length > MAX) list.shift();
};
const now = () => new Date().toISOString();
const text = (v: unknown) => (typeof v === 'string' ? v : v instanceof Error ? `${v.name}: ${v.message}` : JSON.stringify(v))?.slice(0, 500) ?? '';

export function installDiagnostics(api: AxiosInstance) {
    if (installed) return;
    installed = true;
    window.addEventListener('error', e => push(errors, { time: now(), message: text(e.error || e.message), source: e.filename ? `${e.filename}:${e.lineno}` : undefined }));
    window.addEventListener('unhandledrejection', e => push(errors, { time: now(), message: `Unhandled promise: ${text(e.reason)}` }));
    const origError = console.error.bind(console);
    console.error = (...args: unknown[]) => {
        push(errors, { time: now(), message: args.map(text).join(' ') });
        origError(...args);
    };
    api.interceptors.response.use(r => r, (err: AxiosError) => {
        const cfg = err.config;
        const data = err.response?.data as { detail?: unknown } | undefined;
        push(apiErrors, {
            time: now(),
            method: (cfg?.method || '').toUpperCase(),
            url: (cfg?.url || '').split('?')[0],
            status: err.response?.status ?? (err.code || 'network'),
            detail: data?.detail !== undefined ? text(data.detail) : undefined,
        });
        return Promise.reject(err);
    });
}

export function recordPage(path: string) {
    if (pages.length && pages[pages.length - 1].path === path) return;
    push(pages, { time: now(), path });
}

export function collectDiagnostics() {
    const nav = navigator as Navigator & { connection?: { effectiveType?: string } };
    return {
        screen: `${window.screen.width}x${window.screen.height}`,
        viewport: `${window.innerWidth}x${window.innerHeight}`,
        pixel_ratio: window.devicePixelRatio,
        language: navigator.language,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        platform: navigator.platform,
        connection: nav.connection?.effectiveType,
        collected_at: now(),
        pages: [...pages],
        errors: [...errors],
        api_errors: [...apiErrors],
    };
}
