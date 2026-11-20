import React, { createContext, useContext, useState, useEffect } from 'react';
import { api, ModuleSettings } from '../api/client';
import { useAuth } from './AuthContext';

export type { ModuleSettings };

interface SettingsContextType {
    settings: ModuleSettings | null;
    isLoading: boolean;
    refreshSettings: () => Promise<void>;
    isModuleEnabled: (path: string) => boolean;
}

const SettingsContext = createContext<SettingsContextType | null>(null);

const defaultSettings: ModuleSettings = {
    domain_tracking: true,
    internal_kms: true,
    mail2priority: true,
    whatsapp: true,
    wa_relay: true,
    firewall: true,
    acronis: true,
    m365: true,
    priority_sync: true,
    ad: true,
    screenconnect: true,
    telephony: false,
    service_calls: false,
    cdata: true,
    documents: true,
    portfolio: {
        enabled: true,
        submodules: {
            employees: true,
            kb: true,
            network_map: true,
            diagram: true
        }
    }
};

export const SettingsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [settings, setSettings] = useState<ModuleSettings | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const { user } = useAuth();

    const fetchSettings = async () => {
        try {
            setSettings(await api.getModules());
        } catch (e) {
            console.error('[SettingsContext] Failed to fetch module settings:', e);
            setSettings(defaultSettings);
        } finally {
            setIsLoading(false);
        }
    };

    useEffect(() => {
        if (user) {
            setIsLoading(true);
            fetchSettings();
        } else {
            setSettings(null);
            setIsLoading(false);
        }
    }, [user]);

    const isModuleEnabled = (path: string): boolean => {
        if (!settings) return true;

        if (path === 'domain_tracking') return settings.domain_tracking;
        if (path === 'internal_kms') return settings.internal_kms;
        if (path === 'mail2priority') return settings.mail2priority !== false;
        if (path === 'whatsapp') return settings.whatsapp !== false;
        if (path === 'wa_relay') return settings.wa_relay !== false;
        if (path === 'firewall') return settings.firewall !== false;
        if (path === 'acronis') return settings.acronis !== false;
        if (path === 'm365') return settings.m365 !== false;
        if (path === 'priority_sync') return settings.priority_sync !== false;
        if (path === 'ad') return settings.ad !== false;
        if (path === 'screenconnect') return settings.screenconnect !== false;
        if (path === 'telephony') return settings.telephony === true;
        if (path === 'service_calls') return settings.service_calls === true;
        if (path === 'voice_ai') return settings.voice_ai === true;
        if (path === 'cdata') return settings.cdata !== false;
        if (path === 'documents') return settings.documents !== false;
        if (path === 'portfolio') return settings.portfolio.enabled;
        if (path === 'employees') return settings.portfolio.enabled && settings.portfolio.submodules.employees;
        if (path === 'kb') return settings.portfolio.enabled && settings.portfolio.submodules.kb;
        if (path === 'network_map') return settings.portfolio.enabled && settings.portfolio.submodules.network_map;
        if (path === 'diagram') return settings.portfolio.enabled && settings.portfolio.submodules.diagram;

        return true;
    };

    return (
        <SettingsContext.Provider value={{ settings, isLoading, refreshSettings: fetchSettings, isModuleEnabled }}>
            {children}
        </SettingsContext.Provider>
    );
};

export const useSettings = () => {
    const context = useContext(SettingsContext);
    if (!context) {
        throw new Error('useSettings must be used within a SettingsProvider');
    }
    return context;
};
