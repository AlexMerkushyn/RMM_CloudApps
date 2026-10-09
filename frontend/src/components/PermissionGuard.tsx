import React from 'react';
import { useAuth } from '../contexts/AuthContext';
import { User } from '../api/client';

const RANK: Record<string, number> = { none: 0, read: 1, write: 2 };

/**
 * Whether the user has `requiredAccess` on a permission key from the backend catalog
 * (GET /api/rbac/catalog, e.g. 'portfolio.kb'). A category prefix ('portfolio') matches if any
 * key inside it does. The levels come precomputed from /api/auth/me — no inheritance logic here,
 * so the UI always agrees with the backend (which enforces them anyway).
 */
export const checkPermission = (user: User | null, key: string, requiredAccess: 'read' | 'write' | 'none'): boolean => {
    if (!user) return false;
    if (requiredAccess === 'none') return true;
    if (user.is_superuser) return true;
    const perms = user.permissions || {};
    const need = RANK[requiredAccess];
    if (key in perms) return RANK[perms[key]] >= need;
    return Object.entries(perms).some(([k, level]) => k.startsWith(`${key}.`) && RANK[level] >= need);
};

export const checkAnyPermission = (user: User | null, keys: string[], requiredAccess: 'read' | 'write'): boolean =>
    keys.some(k => checkPermission(user, k, requiredAccess));

/** Keys that open the "ניהול" (management) area */
export const OVERVIEW_KEYS = ['companies', 'tickets.forms', 'system.smtp', 'system.modules', 'system.backup'];   // backend MANAGEMENT_KEYS (/system/overview)
// «מודולים ואינטגרציות»: the switches or any module's settings (backend routers/system.py HUB_KEYS)
export const MODULE_SETTINGS_KEYS = ['system.modules', 'system.priority', 'mail2priority.settings', 'whatsapp.settings', 'priority_sync.settings', 'priority_sync.run',
    'priority_sync.cancel', 'm365.settings', 'acronis.settings', 'portfolio.ad', 'domains', 'tickets.forms'];
export const MANAGEMENT_KEYS = [...new Set([...OVERVIEW_KEYS, ...MODULE_SETTINGS_KEYS])];

interface PermissionGuardProps {
    module: string;
    children: React.ReactNode;
    fallback?: React.ReactNode;
    style?: React.CSSProperties;
    interactiveReadOnly?: boolean;
}

export const PermissionGuard: React.FC<PermissionGuardProps> = ({ 
    module, 
    children, 
    fallback = null, 
    style = {},
    interactiveReadOnly = false
}) => {
    const { user } = useAuth();
    
    const hasRead = checkPermission(user, module, 'read');
    const hasWrite = checkPermission(user, module, 'write');
    
    if (!hasRead && !hasWrite) {
        return <>{fallback}</>;
    }
    
    if (!hasWrite) {
        // We use display: 'contents' to ensure that the flexbox properties (like gap) 
        // from the parent container still apply correctly to the children.
        // Opacity and pointer events are applied to each child individually.
        return (
            <div className="permission-guard-readonly" style={{ display: 'contents', ...style }}>
                {React.Children.map(children, (child) => {
                    if (!React.isValidElement(child)) return child;
                    
                    const existingStyle = (child.props as any).style || {};
                    return React.cloneElement(child as React.ReactElement<any>, {
                        disabled: true,
                        style: { 
                            ...existingStyle, 
                            opacity: 0.85, 
                            pointerEvents: interactiveReadOnly ? 'auto' : 'none' 
                        }
                    });
                })}
            </div>
        );
    }
    
    return <>{children}</>;
};

export default PermissionGuard;
