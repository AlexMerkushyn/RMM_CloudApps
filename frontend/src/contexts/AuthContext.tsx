import React, { createContext, useContext, useState, useEffect, useRef } from 'react';
import { api, apiClient, User } from '../api/client';
import { useNavigate } from 'react-router-dom';

interface AuthContextType {
    user: User | null;
    isLoading: boolean;
    /** The server has set the session cookie: load the user and go to the page the person came for */
    login: () => Promise<void>;
    /** Ends this session on the server too (the token is revoked) */
    logout: () => Promise<void>;
    /** Ends the sessions on every device */
    logoutEverywhere: () => Promise<void>;
    /** The session cookie was renewed by the server (after a password change): reload the user */
    renewSession: () => Promise<void>;
    refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [user, setUser] = useState<User | null>(null);
    const [isLoading, setIsLoading] = useState(true);
    const navigate = useNavigate();
    const navigateRef = useRef(navigate);
    navigateRef.current = navigate;

    // an interceptor must know whether a person is signed in without waiting for a re-render
    const hadSession = useRef(false);
    const clearSession = () => {
        hadSession.current = false;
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
            if (error?.response?.status === 401 && hadSession.current && !url.includes('/auth/token') && !url.includes('/auth/mfa/')) {
                clearSession();
                navigateRef.current('/login', { replace: true });
            }
            return Promise.reject(error);
        });
        return () => apiClient.interceptors.response.eject(id);
    }, []);

    // Is there a session? The cookie is httpOnly — only the server can tell
    useEffect(() => {
        try { localStorage.removeItem('token'); } catch { /* a token kept by an older version: gone, the cookie replaced it */ }
        const initAuth = async () => {
            try {
                const userData = await api.getMe();
                hadSession.current = true;
                setUser(userData);
            } catch {
                clearSession();          // 401 = signed out: the login page
            }
            setIsLoading(false);
        };
        initAuth();
    }, []);

    const renewSession = async () => {
        const me = await api.getMe();
        hadSession.current = true;
        setUser(me);
    };

    const login = async () => {
        await renewSession();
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
        <AuthContext.Provider value={{ user, isLoading, login, logout, logoutEverywhere, renewSession, refreshUser }}>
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
