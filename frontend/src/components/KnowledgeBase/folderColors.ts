/**
 * Folder look of the KB / KMS sidebars: a rounded tinted tile with the folder glyph (Notion / Drive style)
 * in one of the palette colors. The color key is stored on the folder (`color`, backend FOLDER_COLORS);
 * no color = blue.
 */
export const FOLDER_COLORS = {
    blue:   { main: '#2563eb', bg: '#e8f0fe', label: 'כחול' },
    violet: { main: '#7c3aed', bg: '#f1eafe', label: 'סגול' },
    teal:   { main: '#0d9488', bg: '#dff5f2', label: 'טורקיז' },
    green:  { main: '#16a34a', bg: '#e5f6ea', label: 'ירוק' },
    amber:  { main: '#d97706', bg: '#fdf2dc', label: 'צהוב' },
    orange: { main: '#ea580c', bg: '#fdebe0', label: 'כתום' },
    rose:   { main: '#e11d48', bg: '#fde6eb', label: 'ורוד' },
    slate:  { main: '#475569', bg: '#edf0f4', label: 'אפור' },
} as const;

export type FolderColorKey = keyof typeof FOLDER_COLORS;
export const DEFAULT_FOLDER_COLOR: FolderColorKey = 'blue';

export const folderColor = (key?: string | null) =>
    FOLDER_COLORS[(key && key in FOLDER_COLORS ? key : DEFAULT_FOLDER_COLOR) as FolderColorKey];
