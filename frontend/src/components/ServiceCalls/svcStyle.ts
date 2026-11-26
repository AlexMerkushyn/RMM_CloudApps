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
    brown: '#8B5A2B',          // «דחיפות» «גבוהה» (owner 2026-11-26)
    bad: '#D32F2F',
};
/** The outlined card every block of the module sits in. */
export const cardSx = { borderRadius: 3, borderColor: SVC.border, boxShadow: SVC.shadow } as const;

/** The tokens of the «Service Calls v3» handoff (owner 2026-11-24, design_handoff_service_calls/README.md). */
export const V3 = {
    transferIn: { bg: '#FFF8E1', border: '#FFD54F' },           // a hand-over waiting for me
    transferOut: { bg: '#E1F5FE', border: '#B3E5FC' },          // my hand-over waiting for the other side
    route: { bg: '#F7F9FC', border: '#D5DEEA', tile: '#1E3A5F' },
    urlChip: { bg: '#E8EDF4', fg: '#1E3A5F' },                  // a filter that came from a link
    newRows: { bg: '#E8F7FD', border: '#B3E5FC', fg: '#0277BD' },
    note: { border: '#FFD54F', bg: '#FFFDF5', tab: '#FFB300', text: '#8A5A00' },
    sendOff: '#B3DDF0',
    incident: { bg: '#FFF5F5', border: '#FFCDD2', badge: '#D32F2F' },
    tag: '#7B1FA2',
    menu: { width: 240, radius: '10px', shadow: '0 8px 24px rgba(0,168,232,.16)' },
} as const;
