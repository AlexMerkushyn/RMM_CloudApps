import React, { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';
import { Alert, Box } from '@mui/material';
import { api } from '../../api/client';
import type { DiagramLibrary } from '../../types/diagram';

/**
 * Self-hosted draw.io (vendor/drawio, served at /drawio/) embedded with the JSON embed protocol.
 *
 * Security: the iframe is sandboxed WITHOUT allow-same-origin, so the editor runs in an opaque
 * origin and cannot read the app's token/localStorage even if a diagram contained active content.
 * Messages are accepted only from this iframe's window. /drawio/ is served with CORS "*" because the
 * opaque-origin editor loads its own files cross-origin.
 */

export type DrawioStatus = 'loading' | 'ready' | 'dirty';

export interface DrawioEditorHandle {
    /** Ask the editor for the current document + SVG preview (result via onExport) */
    requestExport: () => void;
    /** Show a status text in the editor's own status area */
    setStatus: (message: string, modified: boolean) => void;
}

interface DrawioEditorProps {
    xml: string;
    title: string;
    library?: DiagramLibrary | null;
    readOnly?: boolean;
    /** Every change while editing (debounce outside) */
    onChange?: (xml: string) => void;
    /** Explicit save in the editor (Save button / Ctrl+S) */
    onSaveRequest?: (xml: string) => void;
    /** Result of requestExport(): document + SVG preview (UTF-8 text) */
    onExport?: (xml: string, svg: string | null) => void;
    onStatus?: (status: DrawioStatus) => void;
}

const DRAWIO_URL = '/drawio/index.html';

const SANDBOX = 'allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox allow-modals allow-forms';

/** Keep documents uncompressed (readable/searchable in the DB): the <mxfile> attribute wins over config */
const uncompressed = (xml: string) => (/^\s*<mxfile\b/.test(xml) && !/<mxfile[^>]*\scompressed=/.test(xml)
    ? xml.replace(/<mxfile\b/, '<mxfile compressed="false"')
    : xml);

const decodeDataUri = (uri: string | undefined): string | null => {
    if (!uri) return null;
    const comma = uri.indexOf(',');
    if (comma < 0) return null;
    const meta = uri.slice(0, comma);
    const body = uri.slice(comma + 1);
    if (!meta.includes(';base64')) return decodeURIComponent(body);
    const bin = atob(body);
    const bytes = Uint8Array.from(bin, c => c.charCodeAt(0));
    return new TextDecoder('utf-8').decode(bytes);
};

export const DrawioEditor = forwardRef<DrawioEditorHandle, DrawioEditorProps>(({
    xml, title, library, readOnly = false, onChange, onSaveRequest, onExport, onStatus,
}, ref) => {
    const frameRef = useRef<HTMLIFrameElement>(null);
    // No word from draw.io in 20 s = its files did not load (2026-10-22: behind Cloudflare Access without the /drawio bypass
    // every file was a redirect to the login) — say so instead of a white pane
    const [stuck, setStuck] = useState(false);
    const answered = useRef(false);
    useEffect(() => {
        const t = window.setTimeout(() => {
            if (answered.current) return;
            setStuck(true);
            api.raEditorStuck().catch(() => undefined);     // the portal checks Cloudflare now and fixes it if it can
        }, 20000);
        return () => window.clearTimeout(t);
    }, []);
    // Latest props for the message handler without re-registering it
    const props = useRef({ xml, title, library, readOnly, onChange, onSaveRequest, onExport, onStatus });
    useLayoutEffect(() => {
        props.current = { xml, title, library, readOnly, onChange, onSaveRequest, onExport, onStatus };
    });

    const post = useCallback((msg: Record<string, unknown>) => {
        frameRef.current?.contentWindow?.postMessage(JSON.stringify(msg), '*');
    }, []);

    useImperativeHandle(ref, () => ({
        requestExport: () => post({ action: 'export', format: 'svg', embedImages: true }),
        setStatus: (message, modified) => post({ action: 'status', message, modified }),
    }), [post]);

    useEffect(() => {
        const onMessage = (e: MessageEvent) => {
            if (!frameRef.current || e.source !== frameRef.current.contentWindow || typeof e.data !== 'string') return;
            let msg: { event?: string; xml?: string; data?: string };
            try {
                msg = JSON.parse(e.data);
            } catch {
                return;
            }
            const p = props.current;
            if (!answered.current) { answered.current = true; setStuck(false); }
            switch (msg.event) {
                case 'configure': {
                    const lib = p.library;
                    post({
                        action: 'configure',
                        config: {
                            compressXml: false, // readable XML in the database (search, diffs)
                            defaultLibraries: lib?.libraries,
                            libraries: lib ? [{
                                title: { main: lib.title },
                                entries: [{
                                    id: 'cloudapps',
                                    title: { main: lib.title },
                                    desc: { main: 'רכיבי תשתית עם שדות IP, VLAN ותיאור (Ctrl+M לעריכת נתונים)' },
                                    libs: [{ title: { main: lib.title }, data: lib.entries }],
                                }],
                            }] : undefined,
                        },
                    });
                    break;
                }
                case 'init':
                    post({ action: 'load', xml: uncompressed(p.xml), title: p.title, autosave: p.readOnly ? 0 : 1, saveAndExit: 0 });
                    break;
                case 'load':
                    p.onStatus?.('ready');
                    break;
                case 'autosave':
                    if (!p.readOnly && msg.xml) {
                        p.onStatus?.('dirty');
                        p.onChange?.(msg.xml);
                    }
                    break;
                case 'save':
                    if (!p.readOnly && msg.xml) p.onSaveRequest?.(msg.xml);
                    break;
                case 'export':
                    if (msg.xml) p.onExport?.(msg.xml, decodeDataUri(msg.data));
                    break;
                default:
                    break;
            }
        };
        window.addEventListener('message', onMessage);
        return () => window.removeEventListener('message', onMessage);
    }, [post]);

    const params = new URLSearchParams({
        embed: '1', proto: 'json', spin: '1', lang: 'he', ui: 'kennedy',
        configure: '1', libraries: '1', noExitBtn: '1', saveAndExit: '0', stealth: '1',
        ...(library?.libraries ? { libs: library.libraries } : {}),
        ...(readOnly ? { chrome: '0' } : {}),
    });

    return (
        <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', bgcolor: '#f5f5f5' }}>
            {stuck && <Alert severity="error" data-testid="drawio-stuck" sx={{ borderRadius: 0 }}>
                עורך הדיאגרמות לא נטען. אם נכנסתם דרך Cloudflare (גישה מרחוק), הפורטל בודק עכשיו ומתקן לבד אם אפשר — נסו לפתוח שוב בעוד דקה.
                אם זה חוזר: מנהל המערכת ← «ניהול» ← «אבטחה וגישה» ← «גישה מרחוק» ← «עורך הדיאגרמות דרך Cloudflare» ← «תיקון». עד אז אפשר לערוך מהכתובת הישירה.
            </Alert>}
            <iframe
                ref={frameRef}
                title={title}
                src={`${DRAWIO_URL}?${params.toString()}`}
                sandbox={SANDBOX}
                style={{ border: 0, width: '100%', height: '100%', flex: 1 }}
            />
        </Box>
    );
});
DrawioEditor.displayName = 'DrawioEditor';
