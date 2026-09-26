import { createLowlight } from 'lowlight';
import bash from 'highlight.js/lib/languages/bash';
import powershell from 'highlight.js/lib/languages/powershell';
import sql from 'highlight.js/lib/languages/sql';
import json from 'highlight.js/lib/languages/json';
import xml from 'highlight.js/lib/languages/xml';
import python from 'highlight.js/lib/languages/python';
import javascript from 'highlight.js/lib/languages/javascript';
import ini from 'highlight.js/lib/languages/ini';
import dos from 'highlight.js/lib/languages/dos';
import yaml from 'highlight.js/lib/languages/yaml';

/** Languages offered for code blocks (IT support scripts); shared by the editor and read mode. */
export const CODE_LANGUAGES: { id: string; label: string }[] = [
    { id: 'powershell', label: 'PowerShell' },
    { id: 'dos', label: 'CMD / Batch' },
    { id: 'bash', label: 'Bash' },
    { id: 'sql', label: 'SQL' },
    { id: 'json', label: 'JSON' },
    { id: 'xml', label: 'XML / HTML' },
    { id: 'yaml', label: 'YAML' },
    { id: 'ini', label: 'INI / Config' },
    { id: 'python', label: 'Python' },
    { id: 'javascript', label: 'JavaScript' },
];

export const lowlight = createLowlight({ bash, powershell, sql, json, xml, python, javascript, ini, dos, yaml });
