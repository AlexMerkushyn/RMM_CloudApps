/**
 * A link that acts in the page (opens the side panel, retries the writes) — a `ButtonBase`, not `<Link component="button">`: the global
 * rule `button:not(.MuiButtonBase-root)` in index.css turns a plain <button> into a big filled button (found 2026-11-24 on the boards).
 * `DocLink` — a ticket number in the module's mono font; a click opens the ticket beside the page.
 */
import React from 'react';
import { ButtonBase } from '@mui/material';
import { SVC } from './svcStyle';

export const TextLink: React.FC<{ onClick: (e: React.MouseEvent) => void; disabled?: boolean; testid?: string; sx?: object; children: React.ReactNode }> = ({ onClick, disabled, testid, sx, children }) => (
    <ButtonBase disableRipple disabled={disabled} onClick={onClick} data-testid={testid}
        sx={{ font: 'inherit', color: 'primary.dark', verticalAlign: 'baseline', borderRadius: '4px', '&:hover': { textDecoration: 'underline' },
            '&.Mui-focusVisible': { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: 1 }, ...sx }}>
        {children}
    </ButtonBase>
);

export const DocLink: React.FC<{ docno: string; onOpen: (docno: string) => void; testid?: string }> = ({ docno, onOpen, testid }) => (
    <TextLink onClick={e => { e.stopPropagation(); onOpen(docno); }} testid={testid} sx={{ fontFamily: SVC.mono, fontSize: 12.5, fontWeight: 600, flexShrink: 0 }}>
        <bdi dir="ltr">{docno}</bdi>
    </TextLink>
);
