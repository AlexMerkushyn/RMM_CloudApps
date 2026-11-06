/**
 * «לכל השורות» of the import's check step (owner 2026-11-04): one choice — the file's values or the existing employee's —
 * for every row that looks like an existing employee. Pure functions, unit tests in `bulkChoices.test.ts`.
 *
 * Rules: a field that is empty on the chosen side keeps the other side's value (nothing is erased); the status
 * («פעיל» / «לא פעיל») is never decided in bulk — it always has a value, so a file without a status column would turn
 * people who left into active ones (found in review 2026-11-06); it keeps the server's default and is changed only in
 * «השוואה ובחירה». A row a person decided by hand (skip / separate / own merge choices) is left alone.
 */
import type { EmpImportDecision, EmpImportRow, EmpMergePreview } from '../../api/client';

/** the Excel row's side in a comparison (backend `employee_links.FILE_SIDE`) */
export const FILE_SIDE = 'file';
export const STATUS_KEY = '__status__';
export type BulkFrom = 'file' | 'existing';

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
