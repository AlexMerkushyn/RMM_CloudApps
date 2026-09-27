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
        navigate('/');
    };

    const logout = async () => {
        try {
            await api.logout();
        } catch {
            // the session is dropped locally either way
        }
        clearSession();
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
