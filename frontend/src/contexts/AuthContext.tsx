import React, { createContext, useContext, useState, useEffect, useRef } from 'react';
import { api, apiClient, User, setAuthToken } from '../api/client';
import { useNavigate } from 'react-router-dom';

interface AuthContextType {
    user: User | null;
    isLoading: boolean;
    login: (token: string) => Promise<void>;
    /** Ends this session on the server too (the token is revoked) */
    logout: () => Promise<void>;
    /** Ends the sessions on every device */
    logoutEverywhere: () => Promise<void>;
    /** Replace the session token (after a password change) and reload the user */
    applyToken: (token: string) => Promise<void>;
    refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [user, setUser] = useState<User | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const navigate = useNavigate();
    const navigateRef = useRef(navigate);
    navigateRef.current = navigate;

    const clearSession = () => {
        localStorage.removeItem('token');
        setAuthToken(null);
        setUser(null);
    };

    // An expired, revoked or superseded token (password change elsewhere, deactivation) → login page
    useEffect(() => {
        const id = apiClient.interceptors.response.use(undefined, (error) => {
            const url: string = error?.config?.url || '';
            // Remote access (docs/REMOTE_ACCESS.md): the Cloudflare Access session ended → Cloudflare answers the XHR
            // with a redirect (no response here) or the portal with 401 cf_*; a reload shows Cloudflare's login
            const code: string = error?.response?.data?.code || '';
            const tunnel = (() => { try { return sessionStorage.getItem('portal-ingress') === 'tunnel'; } catch { return false; } })();
            if (tunnel && (code.startsWith('cf_') || (!error?.response && error?.code !== 'ERR_CANCELED'))) {
                window.location.reload();
                return Promise.reject(error);
            }
            if (error?.response?.status === 401 && localStorage.getItem('token') && !url.includes('/auth/token') && !url.includes('/auth/mfa/')) {
                clearSession();
                navigateRef.current('/login', { replace: true });
            }
            return Promise.reject(error);
        });
        return () => apiClient.interceptors.response.eject(id);
    }, []);

    // Check for existing token on mount
    useEffect(() => {
        const initAuth = async () => {
            const token = localStorage.getItem('token');
            if (token) {
                setAuthToken(token);
                try {
                    const userData = await api.getMe();
                    setUser(userData);
                } catch (e) {
                    console.error('Failed to restore session', e);
                    clearSession();
                }
            }
            setIsLoading(false);
        };
        initAuth();
    }, []);

    const applyToken = async (token: string) => {
        localStorage.setItem('token', token);
        setAuthToken(token);
        setUser(await api.getMe());
    };

    const login = async (token: string) => {
        await applyToken(token);
        // back to the page the person was sent to the login from (RequireAuth keeps it) — never another site
        let to = '/';
        try {
            const back = sessionStorage.getItem('login.return') || '';
            sessionStorage.removeItem('login.return');
            if (back.startsWith('/') && !back.startsWith('//') && !back.startsWith('/login')) to = back;
        } catch { /* private mode */ }
        navigate(to, { replace: true });
    };

    const logout = async () => {
        let accessLogout: string | null = null;
        try {
            accessLogout = (await api.ssoStatus()).logout_url;
        } catch { /* direct ingress or offline */ }
        try {
            await api.logout();
        } catch {
            // the session is dropped locally either way
        }
        clearSession();
        // through the tunnel: end the Cloudflare Access session too, else the login page signs in again at once
        if (accessLogout) {
            window.location.assign(accessLogout);
            return;
        }
        try { sessionStorage.setItem('sso-skip', '1'); } catch { /* private mode */ }
        navigate('/login');
    };

    const logoutEverywhere = async () => {
        try {
            await api.logoutEverywhere();
        } finally {
            clearSession();
            navigate('/login');
        }
    };

    const refreshUser = async () => {
        try {
            const userData = await api.getMe();
            setUser(userData);
        } catch (e) {
            console.error('Failed to refresh user data', e);
        }
    };

    return (
        <AuthContext.Provider value={{ user, isLoading, login, logout, logoutEverywhere, applyToken, refreshUser }}>
            {children}
        </AuthContext.Provider>
    );
};

export const useAuth = () => {
    const context = useContext(AuthContext);
    if (!context) {
        throw new Error('useAuth must be used within an AuthProvider');
    }
    return context;
};
