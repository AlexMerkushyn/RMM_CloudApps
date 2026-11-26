/**
 * The Excel import with Microsoft 365 and computers (owner 2026-11-26) — pure helpers, tested in importSources.test.ts.
 *
 * Sources: for every field of a new row that looks like a Microsoft 365 user, where the value comes from. A template (one mode
 * per field) decides for every row at once; a row can be changed by hand. The server applies both
 * (services/employee_import_m365.py) — the UI only keeps the choices.
 *
 * Computers: one ScreenConnect computer per new row; the list shows only free computers (no employee, not taken by another row
 * of this import) unless «show all» is on; a taken computer is shared or moved — the UI asks.
 */
import type { EmpScMachine, EmpSourceMode, EmpSourceSide } from '../../api/client';

export const MODES: { value: EmpSourceMode; label: string }[] = [
    { value: 'file_m365', label: 'Excel, ואם ריק — Microsoft 365' },
    { value: 'm365_file', label: 'Microsoft 365, ואם ריק — Excel' },
    { value: 'file', label: 'רק Excel' },
    { value: 'm365', label: 'רק Microsoft 365' },
    { value: 'none', label: 'להשאיר ריק' },
];
export const DEFAULT_MODE: EmpSourceMode = 'file_m365';
export const SIDES: { value: EmpSourceSide; label: string }[] = [
    { value: 'file', label: 'Excel' }, { value: 'm365', label: 'Microsoft 365' }, { value: 'none', label: 'ריק' },
];
export const LINK = '__link__';

/** The fields the template shows: the ones mapped from the file and the ones Microsoft 365 fills, in the company's order. */
export function templateKeys(order: string[], mapped: string[], m365: string[]): string[] {
    const wanted = new Set([...mapped, ...m365]);
    return order.filter(k => wanted.has(k));
}

/** «להחיל על כל העובדים»: the template decides again for every row — the choices by hand go, «לא אותו אדם» stays. */
export function applyTemplate(rows: Record<string, Record<string, string>>): Record<string, Record<string, string>> {
    const out: Record<string, Record<string, string>> = {};
    for (const [row, choice] of Object.entries(rows)) {
        if (choice[LINK] === 'no') out[row] = { [LINK]: 'no' };
    }
    return out;
}

/** A row's choices from its dialog: only what differs from what the template gave is kept as «by hand». */
export function rowChoices(given: Record<string, EmpSourceSide>, chosen: Record<string, EmpSourceSide>, notSame: boolean): Record<string, string> {
    const out: Record<string, string> = {};
    for (const [k, side] of Object.entries(chosen)) {
        if (given[k] !== side) out[k] = side;
    }
    if (notSame) out[LINK] = 'no';
    return out;
}

const local = (v: string | null | undefined) => (v || '').trim().toLowerCase().split('\\').pop()!.split('@')[0];

/** The computer of a new employee: the one ScreenConnect saw this user logged on to — only one free computer may fit. */
export function suggestMachine(who: { email: string; username: string } | undefined, machines: EmpScMachine[], taken: Set<string>): string | null {
    const names = new Set([local(who?.username), local(who?.email)].filter(Boolean));
    if (!names.size) return null;
    const hits = machines.filter(m => !m.removed && !m.employees.length && !taken.has(m.session_id) && names.has(local(m.user_name)));
    return hits.length === 1 ? hits[0].session_id : null;
}

/** The computers a picker offers: free ones, or all of the company's with «show all» (never removed ones). */
export function offered(machines: EmpScMachine[], showAll: boolean, taken: Set<string>, own: string[] = []): EmpScMachine[] {
    return machines.filter(m => !m.removed && !own.includes(m.session_id) && (showAll || (!m.employees.length && !taken.has(m.session_id))));
}

export const machineLabel = (m: Pick<EmpScMachine, 'machine_name' | 'name' | 'session_id'>) => m.machine_name || m.name || m.session_id;
