import React from 'react';

/** Red panda face (hand-drawn SVG, no external assets) for the feedback button. */
export default function RedPandaIcon({ size = 48, title = 'דיווח' }: { size?: number; title?: string }) {
    return (
        <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={title} xmlns="http://www.w3.org/2000/svg">
            <title>{title}</title>
            {/* ears */}
            <g className="rp-ear rp-ear-left">
                <path d="M9 25 C5 12 12 5 24 12 C20 17 14 21 9 25 Z" fill="#5A2414" />
                <path d="M12 22 C10 14 14 10 20 13 C17 16 15 19 12 22 Z" fill="#F7E9DC" />
            </g>
            <g className="rp-ear rp-ear-right">
                <path d="M55 25 C59 12 52 5 40 12 C44 17 50 21 55 25 Z" fill="#5A2414" />
                <path d="M52 22 C54 14 50 10 44 13 C47 16 49 19 52 22 Z" fill="#F7E9DC" />
            </g>
            {/* head */}
            <ellipse cx="32" cy="36" rx="25" ry="21" fill="#D65A2A" />
            <path d="M8 38 C9 50 20 57 32 57 C44 57 55 50 56 38 C52 46 43 50 32 50 C21 50 12 46 8 38 Z" fill="#B8441E" />
            {/* white cheeks, brows and muzzle */}
            <ellipse cx="14" cy="41" rx="6" ry="4.5" fill="#FFF6EE" />
            <ellipse cx="50" cy="41" rx="6" ry="4.5" fill="#FFF6EE" />
            <ellipse cx="22.5" cy="27.5" rx="4.6" ry="2.4" fill="#FFF6EE" transform="rotate(-12 22.5 27.5)" />
            <ellipse cx="41.5" cy="27.5" rx="4.6" ry="2.4" fill="#FFF6EE" transform="rotate(12 41.5 27.5)" />
            <ellipse cx="32" cy="45" rx="12" ry="8.5" fill="#FFF6EE" />
            {/* tear marks */}
            <path d="M23 38 C21.5 42 22.5 46 25.5 49" stroke="#7A2E16" strokeWidth="3" strokeLinecap="round" fill="none" />
            <path d="M41 38 C42.5 42 41.5 46 38.5 49" stroke="#7A2E16" strokeWidth="3" strokeLinecap="round" fill="none" />
            {/* eyes */}
            <ellipse cx="23.5" cy="35" rx="3.4" ry="3.8" fill="#24140D" />
            <ellipse cx="40.5" cy="35" rx="3.4" ry="3.8" fill="#24140D" />
            <circle cx="24.7" cy="33.6" r="1.2" fill="#fff" />
            <circle cx="41.7" cy="33.6" r="1.2" fill="#fff" />
            {/* nose and mouth */}
            <path d="M28.5 41.5 C28.5 39.8 35.5 39.8 35.5 41.5 C35.5 43.3 33.5 44.5 32 44.5 C30.5 44.5 28.5 43.3 28.5 41.5 Z" fill="#24140D" />
            <path d="M32 44.5 V47 M28.5 48 C30 49.6 34 49.6 35.5 48" stroke="#24140D" strokeWidth="1.6" strokeLinecap="round" fill="none" />
        </svg>
    );
}
