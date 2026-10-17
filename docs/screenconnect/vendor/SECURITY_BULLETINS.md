# ScreenConnect security bulletins (summary)

> Source: https://www.connectwise.com/company/trust/security-bulletins — read 2026-10-17. A summary for reference; the bulletins themselves may have been updated.
> Our server: 26.6.6.9747 (checked from Script.ashx, 2026-10-17).

| Date | Bulletin | What | Fixed in | Our server |
|---|---|---|---|---|
| 2026-09-08 | [ScreenConnect Bulletin](https://www.connectwise.com/company/trust/security-bulletins/2026-09-08-screenconnect-bulletin), CVE-2026-84869, «Important» | A condition in the client that may allow files to be transferred and executed through an active remote session without authorization or Host confirmation | 26.6.5. Also: «reinstall your host clients» and «update your access agents». Workaround: remove TransferFiles from roles | Server fixed. Agents: on 2026-10-17, 1820 of 2417 connected agents ran 26.6.6, the rest are older (25.2 – 26.3) — the portal shows them as «סוכן ישן» |
| 2026-03-17 | [ScreenConnect 26.1 Security Hardening](https://www.connectwise.com/company/trust/security-bulletins/2026-03-17-screenconnect-bulletin), CVE-2026-3564, CVSS 9.0 | Server-level cryptographic material (machine keys in the configuration) could be extracted under certain conditions; 26.1 stores and manages them encrypted | 26.1 | Fixed |
| 2025-12-18 | ScreenConnect Certificate Signing Extension 1.0.12 Security Update | The extension may include encrypted configuration values in responses to unauthenticated users | Extension 1.0.12 | Check on the Extensions page if the extension is installed |
| 2025 | ScreenConnect 2025.8 Security Patch | Unauthorized access to configuration data or installation of untrusted extensions | 2025.8 | Fixed |
| 2025 | ScreenConnect 25.2.4 Security Patch | Versions 25.2.3 and earlier | 25.2.4 | Fixed |
| 2024-02 | ScreenConnect 23.9.8 security fix, CVE-2024-1709 (authentication bypass, CVSS 10, exploited) / CVE-2024-1708 (path traversal) | Versions 23.9.7 and earlier | 23.9.8 | Fixed |

Notes for the integration (docs/screenconnect/README.md §2):
- The RESTful API Manager secret gives every method of the extension, including commands on all computers — the portal keeps it Fernet-encrypted and can call only four read methods.
- The extension's endpoint is reachable from the internet on the public address; only the secret protects it (no lockout is documented) — keep it long and random, rotate it when people with access change.
