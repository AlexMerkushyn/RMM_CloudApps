/** Two-factor login through Duo (backend/app/routers/mfa.py, auth.py). */
export interface LoginResponse {
    access_token?: string;
    token_type?: string;
    mfa_required?: boolean;
    mfa_token?: string;
    duo_auth_url?: string;
    duo_available?: boolean;
    duo_error?: string;
    email_fallback?: boolean;
}

export interface MfaStatus {
    duo_active: boolean;
    mfa_enabled: boolean;
    mfa_enabled_at: string | null;
    can_disable: boolean;
    duo_username: string;
}

export interface DuoSettings {
    enabled: boolean;
    client_id: string | null;
    has_secret: boolean;
    api_host: string | null;
    username_field: 'username' | 'email';
    portal_url: string | null;
    users_with_mfa: number;
}

export interface DuoSettingsUpdate {
    enabled: boolean;
    client_id: string | null;
    /** undefined = keep, '' = remove */
    client_secret?: string;
    api_host: string | null;
    username_field: 'username' | 'email';
    portal_url: string | null;
}

/** sessionStorage key: page to return to after turning two-factor on through Duo */
export const MFA_RETURN_KEY = 'mfa_return';
