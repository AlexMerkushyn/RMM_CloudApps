/**
 * «לכל השורות» of the import's check step (owner 2026-11-04): one choice — the file's values or the existing employee's —
 * for every row that looks like an existing employee. Pure functions, unit tests in `bulkChoices.test.ts`.
 *
 * Rules: a field that is empty on the chosen side keeps the other side's value (nothing is erased); the status
 * («פעיל» / «לא פעיל») is never decided in bulk — it always has a value, so a file without a status column would turn
 * people who left into active ones (found in review 2026-11-06); it keeps the server's default and is changed only in
 * «השוואה ובחירה». A row a person decided by hand (skip / separate / own merge choices) is left alone.
 *
 * Owner 2026-11-27: «לאחד ולהחיל על כל השורות» in «השוואה ובחירה» turns one row's choices into a rule (`patternOf`: per field
 * the file, the existing employee or «ריק») and applies it to the same rows (`applyPattern`); a side without a value, or
 * «ריק» where the server does not allow it, keeps the server's choice. The status stays out here too.
 */
import type { EmpImportDecision, EmpImportRow, EmpMergePreview } from '../../api/client';

/** the Excel row's side in a comparison (backend `employee_links.FILE_SIDE`) */
export const FILE_SIDE = 'file';
export const STATUS_KEY = '__status__';
/** «ריק» — the field is left empty (backend `employee_links.EMPTY_SIDE`, owner 2026-11-27) */
export const EMPTY_SIDE = 'empty';
export type BulkFrom = 'file' | 'existing';
/** one row's choices as a rule for the others: per field — the file, the existing employee or «ריק» */
export type Pattern = Record<string, BulkFrom | 'empty'>;

/** The choices of one comparison, or null when the row cannot be merged / has no other side. */
export function bulkChoices(pv: EmpMergePreview, from: BulkFrom): Record<string, string> | null {
    if (pv.blocked) return null;
    const side = from === 'file' ? FILE_SIDE : pv.sides.find(s => s.id !== FILE_SIDE)?.id;
    if (!side) return null;
    const choices: Record<string, string> = {};
    pv.fields.filter(f => f.state === 'conflict').forEach(f => {
        const mine = f.values.find(v => v.side === side)?.value;
        choices[f.key] = mine ? side : f.choice;
    });
    return choices;
}

/** Rows the bulk buttons may decide: matched, mergeable, and not decided by hand (an earlier bulk decision may be replaced). */
export function bulkRows(rows: EmpImportRow[], decisions: Record<string, EmpImportDecision>, bulk: ReadonlySet<string>): EmpImportRow[] {
    return rows.filter(r => r.compare && !r.compare.blocked && (!decisions[String(r.row)] || bulk.has(String(r.row))));
}

export function applyBulk(rows: EmpImportRow[], decisions: Record<string, EmpImportDecision>, bulk: ReadonlySet<string>, from: BulkFrom):
    { decisions: Record<string, EmpImportDecision>; bulk: Set<string> } {
    const next = { ...decisions };
    const marked = new Set(bulk);
    bulkRows(rows, decisions, bulk).forEach(r => {
        const choices = bulkChoices(r.compare!, from);
        if (!choices) return;
        next[String(r.row)] = { action: 'merge', choices };
        marked.add(String(r.row));
    });
    return { decisions: next, bulk: marked };
}

/** The choices of one row («השוואה ובחירה») as a rule (owner 2026-11-27: «להחיל על כל השורות»). The status is left out. */
export function patternOf(pv: EmpMergePreview, choices: Record<string, string>): Pattern {
    const out: Pattern = {};
    Object.entries(choices).forEach(([key, side]) => {
        if (key === STATUS_KEY) return;
        const from = side === EMPTY_SIDE ? 'empty' : side === FILE_SIDE ? 'file' : pv.sides.some(s => s.id === side) ? 'existing' : null;
        if (from) out[key] = from;
    });
    return out;
}

/** A rule applied to another row: a side without a value, or «ריק» where it is not allowed, keeps the server's choice. */
export function choicesFrom(pv: EmpMergePreview, pattern: Pattern): Record<string, string> | null {
    if (pv.blocked) return null;
    const existing = pv.sides.find(s => s.id !== FILE_SIDE)?.id;
    const choices: Record<string, string> = {};
    pv.fields.filter(f => f.state !== 'same').forEach(f => {
        const want = pattern[f.key];
        const side = want === 'file' ? FILE_SIDE : want === 'existing' ? existing : undefined;
        if (want === 'empty' && f.can_empty) choices[f.key] = EMPTY_SIDE;
        else if (side && f.values.find(v => v.side === side)?.value) choices[f.key] = side;
        else choices[f.key] = f.choice;
    });
    return choices;
}

/** «לאחד ולהחיל על כל השורות»: the same rule for every row the bulk buttons may decide, except the one it came from. */
export function applyPattern(rows: EmpImportRow[], decisions: Record<string, EmpImportDecision>, bulk: ReadonlySet<string>, pattern: Pattern,
    except: number): { decisions: Record<string, EmpImportDecision>; bulk: Set<string> } {
    const next = { ...decisions };
    const marked = new Set(bulk);
    bulkRows(rows, decisions, bulk).filter(r => r.row !== except).forEach(r => {
        const choices = choicesFrom(r.compare!, pattern);
        if (!choices) return;
        next[String(r.row)] = { action: 'merge', choices };
        marked.add(String(r.row));
    });
    return { decisions: next, bulk: marked };
}
