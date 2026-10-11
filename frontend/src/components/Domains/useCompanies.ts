import { useEffect, useState } from 'react';
import { api } from '../../api/client';

/** Companies for the domain pickers (loaded once). */
let companiesCache: { id: string; name: string }[] | null = null;

export const useCompanies = () => {
    const [list, setList] = useState(companiesCache || []);
    useEffect(() => { if (!companiesCache) api.getCompanies().then(c => { companiesCache = c.map(x => ({ id: x.id, name: x.name })); setList(companiesCache); }).catch(() => undefined); }, []);
    return list;
};

