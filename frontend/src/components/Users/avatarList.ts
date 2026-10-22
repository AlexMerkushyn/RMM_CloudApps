/** The 30 profile icons (owner 2026-10-22) — stored as `icon:<key>`; the picture component is avatars.tsx. */
export interface AvatarDef { key: string; emoji: string; bg: string; label: string }

export const AVATARS: AvatarDef[] = [
    // funny
    { key: 'fox', emoji: '🦊', bg: '#ffe0b2', label: 'שועל' }, { key: 'panda', emoji: '🐼', bg: '#e0e0e0', label: 'פנדה' },
    { key: 'cat', emoji: '🐱', bg: '#fff3e0', label: 'חתול' }, { key: 'dog', emoji: '🐶', bg: '#efebe9', label: 'כלב' },
    { key: 'owl', emoji: '🦉', bg: '#d7ccc8', label: 'ינשוף' }, { key: 'penguin', emoji: '🐧', bg: '#e3f2fd', label: 'פינגווין' },
    { key: 'unicorn', emoji: '🦄', bg: '#f3e5f5', label: 'חד-קרן' }, { key: 'robot', emoji: '🤖', bg: '#e0f7fa', label: 'רובוט' },
    { key: 'alien', emoji: '👽', bg: '#e8f5e9', label: 'חייזר' }, { key: 'ninja', emoji: '🥷', bg: '#cfd8dc', label: 'נינג׳ה' },
    { key: 'cool', emoji: '😎', bg: '#fff9c4', label: 'משקפי שמש' }, { key: 'nerd', emoji: '🤓', bg: '#fffde7', label: 'חנון' },
    { key: 'monkey', emoji: '🐵', bg: '#ffecb3', label: 'קוף' }, { key: 'koala', emoji: '🐨', bg: '#eceff1', label: 'קואלה' },
    { key: 'lion', emoji: '🦁', bg: '#ffe082', label: 'אריה' },
    // serious / tech
    { key: 'rocket', emoji: '🚀', bg: '#e8eaf6', label: 'טיל' }, { key: 'shield', emoji: '🛡️', bg: '#e3f2fd', label: 'מגן' },
    { key: 'gear', emoji: '⚙️', bg: '#eceff1', label: 'גלגל שיניים' }, { key: 'laptop', emoji: '💻', bg: '#e1f5fe', label: 'מחשב' },
    { key: 'satellite', emoji: '🛰️', bg: '#ede7f6', label: 'לוויין' }, { key: 'lightning', emoji: '⚡', bg: '#fff8e1', label: 'ברק' },
    { key: 'globe', emoji: '🌐', bg: '#e0f2f1', label: 'גלובוס' }, { key: 'key', emoji: '🔑', bg: '#fff3e0', label: 'מפתח' },
    // business
    { key: 'businessman', emoji: '👨‍💼', bg: '#e3f2fd', label: 'איש עסקים' }, { key: 'businesswoman', emoji: '👩‍💼', bg: '#fce4ec', label: 'אשת עסקים' },
    { key: 'technologist', emoji: '🧑‍💻', bg: '#e8f5e9', label: 'מתכנת/ת' }, { key: 'engineer', emoji: '🧑‍🔧', bg: '#fff3e0', label: 'טכנאי/ת' },
    { key: 'briefcase', emoji: '💼', bg: '#efebe9', label: 'תיק' }, { key: 'chart', emoji: '📈', bg: '#e8f5e9', label: 'גרף' },
    { key: 'handshake', emoji: '🤝', bg: '#fff8e1', label: 'לחיצת יד' },
];

export const GENDERS: { value: string; label: string }[] = [
    { value: '', label: '—' }, { value: 'male', label: 'זכר' }, { value: 'female', label: 'נקבה' }, { value: 'other', label: 'אחר' },
];
