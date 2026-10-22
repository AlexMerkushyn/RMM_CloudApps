/**
 * The «מקור» icons of Excel, Priority and Microsoft 365 (owner 2026-10-22: drawn after the owner's pictures — the Excel tile
 * with the white X over the green sheet, Priority's three shapes, the Microsoft 365 ribbons with the «M365» tag).
 * Multi-coloured, so the `color` of the column is not used.
 */
import React, { useId } from 'react';
import { SvgIcon, type SvgIconProps } from '@mui/material';

export const ExcelSourceIcon: React.FC<SvgIconProps> = props => (
    <SvgIcon viewBox="0 0 24 24" {...props}>
        <rect x="7" y="2" width="15" height="20" rx="2.6" fill="#1f7a3d" />
        <path d="M9.6 2h4.9v7H7V4.6A2.6 2.6 0 0 1 9.6 2z" fill="#6fcf62" />
        <path d="M14.5 2h4.9A2.6 2.6 0 0 1 22 4.6V9h-7.5z" fill="#9be07a" />
        <path d="M7 9h7.5v6.5H7z" fill="#3c9c4a" />
        <rect x="2" y="6.5" width="11" height="11" rx="2.2" fill="#107c41" />
        <path d="M4.9 8.9h2.05l1.1 2.05 1.12-2.05h1.96L9.1 12l2.05 3.1H9.17l-1.13-2.12-1.12 2.12H4.95L7 12z" fill="#fff" />
    </SvgIcon>
);

export const PrioritySourceIcon: React.FC<SvgIconProps> = props => (
    <SvgIcon viewBox="0 0 24 24" {...props}>
        <path d="M5.2 0.6h2.6c.6 0 1 .4 1 1v8.1c0 .55-.28 1.05-.75 1.34L3.4 13.9c-.62.38-1.4-.07-1.4-.8V3.8A3.2 3.2 0 0 1 5.2.6z" fill="#5bc8fb" />
        <path d="M10.8.6h5.4a5.8 5.8 0 0 1 5.8 5.8v10.1c0 .95-.77 1.7-1.7 1.7h-.35c-.6 0-1.1-.5-1.1-1.1V8.2c0-1.1-.9-2-2-2h-5.05c-.55 0-1-.45-1-1V1.6c0-.55.45-1 1-1z" fill="#3d38e0" />
        <path d="M8.3 11.8h4.9c.6 0 1.05.45 1.05 1.05v3.1c0 .58-.47 1.05-1.05 1.05h-2.1c-.83 0-1.5.67-1.5 1.5v3.4c0 .6-.47 1.05-1.05 1.05H3.95c-.58 0-1.05-.47-1.05-1.05V17.2a5.4 5.4 0 0 1 5.4-5.4z" fill="#a24cf7" />
    </SvgIcon>
);

export const M365SourceIcon: React.FC<SvgIconProps> = props => {
    const id = useId().replace(/:/g, '');           // the gradients' ids, one set per icon on the page
    return (
        <SvgIcon viewBox="0 0 24 24" {...props}>
            <defs>
                <linearGradient id={`${id}a`} x1="0.85" y1="0" x2="0.15" y2="1">
                    <stop offset="0" stopColor="#1a4fd6" /><stop offset="0.25" stopColor="#1f9bf0" /><stop offset="0.6" stopColor="#3fbf6f" /><stop offset="1" stopColor="#f6b622" />
                </linearGradient>
                <linearGradient id={`${id}b`} x1="0.8" y1="0" x2="0.2" y2="1">
                    <stop offset="0" stopColor="#8a4cf2" /><stop offset="0.55" stopColor="#e64f97" /><stop offset="1" stopColor="#f7883d" />
                </linearGradient>
            </defs>
            <path d="M7.7 2.4h9.1c.85 0 1.4.85 1.1 1.65l-1.3 3.35h-2.4c-.75 0-1.35.5-1.55 1.2l-2.6 9.3c-.6 2.05-2.45 3.5-4.6 3.5H3.7c-.85 0-1.45-.85-1.15-1.65L6.2 3.6c.25-.7.8-1.2 1.5-1.2z" fill={`url(#${id}a)`} />
            <path d="M14.2 7.4h6.1c.85 0 1.45.85 1.15 1.65l-3.75 10.5c-.32.9-1.15 1.45-2.1 1.45H8.9c1.6-.4 2.75-1.65 3.15-3.2l2.15-10.4z" fill={`url(#${id}b)`} />
            <rect x="8.6" y="15.2" width="14.9" height="7.6" rx="1.7" fill="#111" />
            <text x="16.05" y="21.2" textAnchor="middle" fontSize="5.6" fontWeight="700" fontFamily="Arial, sans-serif" fill="#fff">M365</text>
        </SvgIcon>
    );
};
