/**
 * The look of «קריאות שירות» (redesign 2026-11-22 after the owner's Claude Design handoff «Service Calls v2»): the state chips —
 * every state its own colour (before, «משויכת» and «בטיפול» looked the same) — and the few tokens the module's screens share.
 * Colours are the portal palette (theme/colors.ts); text colours are the dark steps so a chip stays readable.
 */
export const STATE_STYLE: Record<string, { bg: string; fg: string }> = {
    unassigned: { bg: '#FFF4D6', fg: '#8A5A00' },
    assigned: { bg: '#E1F5FE', fg: '#0277BD' },
    in_progress: { bg: '#0277BD', fg: '#FFFFFF' },
    waiting: { bg: '#ECEFF1', fg: '#455A64' },
    onsite: { bg: '#E8EDF4', fg: '#1E3A5F' },
    quote: { bg: '#E8EDF4', fg: '#1E3A5F' },
    lab: { bg: '#E8EDF4', fg: '#1E3A5F' },
    closed: { bg: '#E3F8EC', fg: '#00733A' },
    final: { bg: '#E3F8EC', fg: '#00733A' },
    cancelled: { bg: '#ECEFF1', fg: '#455A64' },
};
/** The dot before a state in the queue's state tabs. */
export const STATE_DOT: Record<string, string> = {
    unassigned: '#FFB300', assigned: '#4FC3F7', in_progress: '#0277BD', waiting: '#90A4AE', onsite: '#1E3A5F', quote: '#1E3A5F', lab: '#1E3A5F',
    closed: '#00C853', final: '#00C853', cancelled: '#B0BEC5',
};
export const SVC = {
    border: '#E3F2FD',
    rowLine: '#EEF4F8',
    elevated: '#F5F9FC',
    sky: '#E1F5FE',
    hint: '#78909C',
    shadow: '0 2px 8px rgba(0,168,232,.08)',
    mono: '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
    ok: '#00733A',
    warn: '#B26A00',
    bad: '#D32F2F',
};
/** The outlined card every block of the module sits in. */
export const cardSx = { borderRadius: 3, borderColor: SVC.border, boxShadow: SVC.shadow } as const;
