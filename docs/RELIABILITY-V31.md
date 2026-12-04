# v31 admin plan fixes and deployment safety

- Grant actions now default to the advertised Max plan, not legacy Pro.
- Invalid plan IDs and invalid durations are rejected rather than reporting success for a grant that resolves to Free. Cancelling a web prompt no longer grants a plan.
- Startup seeds missing default tiers even if Free already exists, without intentionally replacing edited existing plans.
- Existing grants still expire at the time assigned and a new grant replaces the old expiry; quotas and local API limits remain separate.
- The automated suite passes using fakes; it does not certify every bot command or production Google/Telegram integrations. The old deployment is unaffected until deployed.
- IMPORTANT: on the observed deployment the active DB is /app/data/driveup.sqlite3 but the disk is mounted at /app/data/downloads. Do not deploy or change DB_PATH before a consistent SQLite backup and planned migration. A backup is a point-in-time snapshot: changes made afterwards must not be overwritten. Database backups can contain credentials.
- The separate Telegram API's historical directory failure remains undiagnosed; TCP 8081 was reachable on a later instance. This ZIP alone does not repair that service.
