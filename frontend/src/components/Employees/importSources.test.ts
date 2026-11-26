import { describe, expect, it } from 'vitest';
import type { EmpScMachine } from '../../api/client';
import { applyTemplate, LINK, offered, rowChoices, suggestMachine, templateKeys } from './importSources';

const machine = (id: string, user: string | null, employees: string[] = [], removed = false): EmpScMachine => ({
    session_id: id, name: id, machine_name: id.toUpperCase(), user_name: user, status: 'online', os_name: null, serial: null, model: null,
    is_server: false, last_connected_at: null, removed, employees,
});

describe('importSources', () => {
    it('template keys: mapped and M365 fields in the company order', () => {
        expect(templateKeys(['full_name', 'email', 'first', 'last', 'notes'], ['notes', 'email'], ['first', 'email'])).toEqual(['email', 'first', 'notes']);
    });
    it('apply to all: choices by hand go, «not the same person» stays', () => {
        expect(applyTemplate({ 1: { email: 'file' }, 2: { [LINK]: 'no', email: 'm365' }, 3: {} })).toEqual({ 2: { [LINK]: 'no' } });
    });
    it('a row keeps only what differs from the template', () => {
        expect(rowChoices({ email: 'file', phone: 'm365' }, { email: 'file', phone: 'none' }, false)).toEqual({ phone: 'none' });
        expect(rowChoices({ email: 'file' }, { email: 'file' }, true)).toEqual({ [LINK]: 'no' });
    });
    it('suggests the one free computer the user was logged on to', () => {
        const ms = [machine('a', 'CORP\\dana'), machine('b', 'CORP\\eli'), machine('c', 'CORP\\eli', ['x']), machine('d', 'dana', [], true)];
        expect(suggestMachine({ email: 'Dana@corp.co.il', username: '' }, ms, new Set())).toBe('a');
        expect(suggestMachine({ email: '', username: 'eli@corp.local' }, ms, new Set())).toBe('b');          // c belongs to someone
        expect(suggestMachine({ email: 'dana@x', username: '' }, ms, new Set(['a']))).toBeNull();             // taken by another row
        expect(suggestMachine({ email: '', username: '' }, ms, new Set())).toBeNull();
        expect(suggestMachine({ email: 'eli@x', username: '' }, [...ms, machine('e', 'eli')], new Set())).toBeNull();   // two fit
    });
    it('offers free computers, all with «show all», never removed ones', () => {
        const ms = [machine('a', null), machine('b', null, ['x']), machine('c', null, [], true), machine('d', null)];
        expect(offered(ms, false, new Set(['d'])).map(m => m.session_id)).toEqual(['a']);
        expect(offered(ms, true, new Set(['d'])).map(m => m.session_id)).toEqual(['a', 'b', 'd']);
        expect(offered(ms, true, new Set(), ['a']).map(m => m.session_id)).toEqual(['b', 'd']);
    });
});
