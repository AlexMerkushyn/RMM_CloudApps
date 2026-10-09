/** «מאגר מידע פנימי»: the icon of each article kind (types/kms.ts KIND_LABEL) */
import React from 'react';
import { Code as CodeIcon, Description as ArticleIcon, ListAlt as HowtoIcon, Terminal as ScriptIcon } from '@mui/icons-material';
import type { KmsKind } from '../../types/kms';

export const KIND_ICON: Record<KmsKind, React.ReactElement> = {
    article: <ArticleIcon fontSize="small" />, howto: <HowtoIcon fontSize="small" />, script: <ScriptIcon fontSize="small" />, code: <CodeIcon fontSize="small" />,
};
export const KIND_COLOR: Record<KmsKind, string> = { article: '#1976d2', howto: '#2e7d32', script: '#6a1b9a', code: '#e65100' };
