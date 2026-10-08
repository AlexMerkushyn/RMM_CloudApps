/**
 * How many switched-on modules need attention (warn / error / not set up) — the badge on «ניהול» in the header
 * (docs/MODULES_HUB.md). Only for users who switch modules; read every 5 minutes and on every page of «מודולים» (`refresh`).
 */
import { useEffect, useState } from 'react';
import { api } from '../../api/client';

const EVERY = 5 * 60 * 1000;

export const useModulesAttention = (enabled: boolean, refresh: string) => {
    const [names, setNames] = useState<string[]>([]);
    useEffect(() => {
        if (!enabled) return;
        let alive = true;
        const load = () => api.modulesStatus()
            .then(r => { if (alive) setNames(Object.entries(r.modules).filter(([, m]) => m.enabled && ['warn', 'error', 'setup'].includes(m.state)).map(([k]) => k)); })
            .catch(() => undefined);
        load();
        const t = window.setInterval(load, EVERY);
        return () => { alive = false; window.clearInterval(t); };
    }, [enabled, refresh]);
    return enabled ? names : [];
};
