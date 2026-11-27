import { describe, expect, it } from 'vitest';
import type { EmpImportDecision, EmpImportRow, EmpMergeField, EmpMergePreview } from '../../api/client';
import { applyBulk, applyPattern, bulkChoices, bulkRows, choicesFrom, EMPTY_SIDE, patternOf, STATUS_KEY } from './bulkChoices';

const EX = 'emp-1';
const field = (key: string, file: string, existing: string, state: EmpMergeField['state'] = 'conflict', choice = EX): EmpMergeField => ({
    key, label: key, priority: null, state, choice,
    values: [{ side: EX, label: 'x', value: existing }, { side: 'file', label: 'f', value: file }],
});
const preview = (fields: EmpMergeField[], status: EmpMergeField | null = null, blocked: string | null = null): EmpMergePreview =>
    ({ blocked, keep: EX, sides: [{ id: EX } as never, { id: 'file' } as never], fields, status, notes: [], conflicts: fields.length });
const row = (n: number, compare?: EmpMergePreview): EmpImportRow => ({ row: n, name: `r${n}`, action: 'suggest', problems: [], compare } as never);
const statusField = (): EmpMergeField => field(STATUS_KEY, 'פעיל', 'לא פעיל');

describe('bulkChoices', () => {
    it('file: takes the file value in every differing field', () => {
        expect(bulkChoices(preview([field('תפקיד', 'מנהל', 'מורה'), field('טלפון', '050', '052')]), 'file')).toEqual({ 'תפקיד': 'file', 'טלפון': 'file' });
    });
    it('existing: keeps the existing employee', () => {
        expect(bulkChoices(preview([field('תפקיד', 'מנהל', 'מורה')]), 'existing')).toEqual({ 'תפקיד': EX });
    });
    it('a field empty on the chosen side keeps the other side', () => {
        expect(bulkChoices(preview([field('תפקיד', '', 'מורה')]), 'file')).toEqual({ 'תפקיד': EX });
        expect(bulkChoices(preview([field('תפקיד', 'מנהל', '', 'conflict', 'file')]), 'existing')).toEqual({ 'תפקיד': 'file' });   // the server's own choice stays
    });
    it('never decides the status (a leaver must not turn active because the file has no status column)', () => {
        const pv = preview([field('תפקיד', 'מנהל', 'מורה')], statusField());
        for (const from of ['file', 'existing'] as const) expect(Object.keys(bulkChoices(pv, from)!)).not.toContain(STATUS_KEY);
    });
    it('a blocked comparison gives nothing', () => {
        expect(bulkChoices(preview([field('a', 'x', 'y')], null, 'לא ניתן לאחד'), 'file')).toBeNull();
    });
});

describe('applyBulk', () => {
    const rows = [row(1, preview([field('a', 'x', 'y')])), row(2, preview([field('a', 'x', 'y')])), row(3), row(4, preview([field('a', 'x', 'y')], null, 'חסום'))];

    it('decides only matched, mergeable rows', () => {
        const r = applyBulk(rows, {}, new Set(), 'file');
        expect(Object.keys(r.decisions)).toEqual(['1', '2']);
        expect(r.decisions['1']).toEqual({ action: 'merge', choices: { a: 'file' } });
        expect([...r.bulk]).toEqual(['1', '2']);
    });
    it('leaves a decision a person made by hand (skip, separate, own merge)', () => {
        const hand: Record<string, EmpImportDecision> = { '1': { action: 'skip' }, '2': { action: 'merge', choices: { a: EX } } };
        const r = applyBulk(rows, hand, new Set(), 'file');
        expect(r.decisions).toEqual(hand);
        expect(bulkRows(rows, hand, new Set())).toEqual([]);
    });
    it('a second bulk press replaces the first bulk decision', () => {
        const first = applyBulk(rows, {}, new Set(), 'file');
        const second = applyBulk(rows, first.decisions, first.bulk, 'existing');
        expect(second.decisions['1']).toEqual({ action: 'merge', choices: { a: EX } });
    });
    it('a row changed by hand after a bulk press is no longer a bulk row', () => {
        const first = applyBulk(rows, {}, new Set(), 'file');
        const hand = { ...first.decisions, '1': { action: 'merge', choices: { a: EX } } as EmpImportDecision };
        const bulk = new Set([...first.bulk].filter(x => x !== '1'));
        expect(applyBulk(rows, hand, bulk, 'file').decisions['1']).toEqual({ action: 'merge', choices: { a: EX } });
    });
});

describe('«לאחד ולהחיל על כל השורות» (owner 2026-11-27)', () => {
    const EX2 = 'emp-2';
    const other = (fields: EmpMergeField[]): EmpMergePreview => ({ ...preview(fields.map(f => ({
        ...f, choice: f.choice === EX ? EX2 : f.choice, values: f.values.map(v => v.side === EX ? { ...v, side: EX2 } : v) }))),
        sides: [{ id: EX2 } as never, { id: 'file' } as never] });
    const filled = (key: string, existing: string): EmpMergeField => ({ ...field(key, '', existing, 'filled'), can_empty: true });

    it('one row\'s choices become a rule per field: the column, and «ריק» as the column that was empty; the status is left out', () => {
        const pv = preview([field('תפקיד', 'מנהל', 'מורה'), filled('מספר עובד', 'aaront'), field('טלפון', '050', '052')], statusField());
        expect(patternOf(pv, { 'תפקיד': 'file', 'מספר עובד': EMPTY_SIDE, 'טלפון': EX, [STATUS_KEY]: 'file' }))
            .toEqual({ 'תפקיד': { from: 'file' }, 'מספר עובד': { from: 'file', empty: true }, 'טלפון': { from: 'existing' } });
    });
    it('the rule on another row uses that row\'s own existing employee', () => {
        const pv = other([field('תפקיד', 'מנהל', 'מורה'), filled('מספר עובד', 'abbyk'), field('טלפון', '050', '052')]);
        expect(choicesFrom(pv, { 'תפקיד': { from: 'file' }, 'מספר עובד': { from: 'file', empty: true }, 'טלפון': { from: 'existing' } }))
            .toEqual({ 'תפקיד': 'file', 'מספר עובד': EMPTY_SIDE, 'טלפון': EX2 });
    });
    it('the chosen column with a value on another row gives that value, also when «ריק» was chosen on the first row', () => {
        const pv = other([field('מספר עובד', '17', 'abbyk')]);
        expect(choicesFrom(pv, { 'מספר עובד': { from: 'file', empty: true } })).toEqual({ 'מספר עובד': 'file' });
    });
    it('an empty column keeps the server\'s choice unless «ריק» was chosen and is allowed', () => {
        const pv = other([field('תפקיד', '', 'מורה'), { ...field('שם', '', 'b', 'filled'), can_empty: false }]);
        expect(choicesFrom(pv, { 'תפקיד': { from: 'file' }, 'שם': { from: 'file', empty: true } })).toEqual({ 'תפקיד': EX2, 'שם': EX2 });
    });
    it('applies to the other undecided rows and leaves rows decided by hand alone', () => {
        const rows = [row(1, preview([filled('מספר עובד', 'x')])), row(2, other([filled('מספר עובד', 'y')])),
            row(3, other([filled('מספר עובד', 'z')]))];
        const hand: Record<string, EmpImportDecision> = { '3': { action: 'skip' } };
        const r = applyPattern(rows, hand, new Set(), { 'מספר עובד': { from: 'file', empty: true } }, 1);
        expect(r.decisions).toEqual({ '2': { action: 'merge', choices: { 'מספר עובד': EMPTY_SIDE } }, '3': { action: 'skip' } });
        expect([...r.bulk]).toEqual(['2']);
    });
});
