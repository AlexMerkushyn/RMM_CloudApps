import React from 'react';
import { useAuth } from '../contexts/AuthContext';
import { User } from '../api/client';

export const checkPermission = (user: User | null, modulePath: string, requiredAccess: 'read' | 'write' | 'none'): boolean => {
    if (!user) return false;
    if (user.group?.name === 'Creator') {
        // Superuser bypass: 'Creator' group always has full access to all modules,
        // even if not explicitly defined in permissions.
        return true;
    }
    
    const permissions = user.group?.permissions || {};
    const parts = modulePath.split('.');
    let current: any = permissions;
    let foundAccess = 'none';

    // Get the base access level of the top-level module first
    if (current && typeof current === 'object') {
        const rootPart = parts[0];
        if (rootPart in current) {
            const rootModule = current[rootPart];
            if (typeof rootModule === 'object') {
                foundAccess = rootModule._access || 'none';
            } else if (typeof rootModule === 'string') {
                foundAccess = rootModule;
            }
            
            // Now attempt to traverse deeper
            current = rootModule;
            for (let i = 1; i < parts.length; i++) {
                const part = parts[i];
                if (current && typeof current === 'object' && part in current) {
                    current = current[part];
                    if (typeof current === 'object') {
                        // Only update if explicit access is defined (inherit parent otherwise)
                        if (current._access) {
                            foundAccess = current._access;
                        }
                    } else if (typeof current === 'string') {
                        foundAccess = current;
                    }
                } else {
                    // Logic: If the submodule key is not found, it implicitly INHERITS 
                    // the foundAccess from its parent (last stored value).
                    break;
                }
            }
        }
    }

    if (requiredAccess === 'write' && foundAccess !== 'write') return false;
    if (requiredAccess === 'read' && foundAccess !== 'read' && foundAccess !== 'write') return false;
    if (requiredAccess === 'none' && foundAccess === 'none') return true;
    
    return true;
};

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
