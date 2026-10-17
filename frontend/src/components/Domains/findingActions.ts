import { createContext } from 'react';
import type { Finding } from '../../types/domain';

/** The domain page gives the findings lists (ReportTabs) the «מקובל / שינוי רמה / לא לשלוח במייל» menu (domains:write). */
export const FindingActions = createContext<{ act: (f: Finding) => void } | null>(null);
