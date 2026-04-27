import React, { createContext, useContext, useState, useEffect } from 'react';
import { api } from '../api/client';
import { useAuth } from './AuthContext';

export interface ModuleSettings {
    open_ticket: boolean;
    domain_tracking: boolean;
    internal_kms: boolean;
    portfolio: {
        enabled: boolean;
        submodules: {
            employees: boolean;
            kb: boolean;
            rmm: boolean;
            network_map: boolean;
            diagram: boolean;
        }
    }
}

interface SettingsContextType {
    settings: ModuleSettings | null;
    isLoading: boolean;
    refreshSettings: () => Promise<void>;
    isModuleEnabled: (path: string) => boolean;
}

const SettingsContext = createContext<SettingsContextType | null>(null);

const defaultSettings: ModuleSettings = {
    open_ticket: true,
    domain_tracking: true,
    internal_kms: true,
    portfolio: {
        enabled: true,
        submodules: {
            employees: true,
            kb: true,
            rmm: true,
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
            const data = await api.getBackupSettings();
            if (data.module_settings) {
                setSettings(data.module_settings);
            } else {
                setSettings(defaultSettings);
            }
        } catch (e) {
            console.error('[SettingsContext] Failed to fetch module settings:', e);
            setSettings(defaultSettings);
        } finally {
            setIsLoading(false);
        }
    };

    useEffect(() => {
        if (user) {
            fetchSettings();
        } else {
            setSettings(null);
            setIsLoading(false);
        }
    }, [user]);

    const isModuleEnabled = (path: string): boolean => {
        if (!settings) return true;

        if (path === 'open_ticket') return settings.open_ticket;
        if (path === 'domain_tracking') return settings.domain_tracking;
        if (path === 'internal_kms') return settings.internal_kms;
        if (path === 'portfolio') return settings.portfolio.enabled;
        if (path === 'employees') return settings.portfolio.enabled && settings.portfolio.submodules.employees;
        if (path === 'kb') return settings.portfolio.enabled && settings.portfolio.submodules.kb;
        if (path === 'rmm') return settings.portfolio.enabled && settings.portfolio.submodules.rmm;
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
