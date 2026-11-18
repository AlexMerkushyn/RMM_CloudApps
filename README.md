# RMM CloudApps (v2.38.0)

Service Support Platform — MSP portal: companies portfolio, knowledge base, draw.io diagrams, domain monitoring
(DNS / mail / SSL / registration with optional Cloudflare and other integrations), feedback reports, Duo two-factor
login, SSL management of the portal itself (Let's Encrypt). As-built description: `docs/PROJECT_STATE.md`;
changes: `CHANGELOG.md`; installation: `deployment_guide.md`.

## Automated Deployment
Push to `main` runs the production deploy through GitHub Actions (self-hosted runner → `update.sh` on the server).
Development happens on `beta`.

### Monitoring
Deployment logs are available on the server at:
`/var/log/servicedesk/deploy.log`
