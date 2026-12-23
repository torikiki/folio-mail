# Reporting a security issue

Use [GitHub private reporting](https://github.com/torikiki/folio-mail/security/advisories/new) if available. If unavailable, request a private contact channel in an issue using only the words “Private security contact requested”. Keep details private until a fix is coordinated.

Include the version, platform, impact and steps with fictional data. Redact launch URLs, tokens, credentials, addresses, message bodies, screenshots, logs and local paths. Never upload a mailbox, profile, backup or exported settings.

## Protect your data

The SQLite cache and backups contain readable mail. Use a protected Windows account, restrict access to the profile directory and secure backup copies. The test profile is a separate data directory with network access. Never try an unreviewed patch with a real account.

If a secret is exposed, revoke it with the provider first. Removing the latest copy from the repository cannot recall copies already downloaded.
