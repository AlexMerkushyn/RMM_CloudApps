/** what every part of «מרכז הידע» shares: the «רק מה שזמין לי» filter, the reader's permissions and the permissions' names */
import { createContext, useContext } from 'react';
import type { HelpArticle } from './content';

export interface HelpCtxValue {
    onlyMine: boolean;
    setOnlyMine: (v: boolean) => void;
    visible: (a: HelpArticle) => boolean;
    can: (key: string) => boolean;
    moduleOn: (key: string) => boolean;
    labels: Record<string, string>;          // permission key → its Hebrew name (GET /rbac/catalog)
    openNav: () => void;
}

export const HelpCtx = createContext<HelpCtxValue>({
    onlyMine: false, setOnlyMine: () => undefined, visible: () => true, can: () => true, moduleOn: () => true, labels: {}, openNav: () => undefined,
});

export const useHelp = () => useContext(HelpCtx);

/** the address of an article (and a section) */
export const helpHref = (a: { category: string; slug: string }, anchor?: string | null) => `/help/${a.category}/${a.slug}${anchor ? `#${anchor}` : ''}`;

/** reading time in minutes (≈180 Hebrew words a minute) */
export const readingMinutes = (words: number) => Math.max(1, Math.round(words / 180));
