# Changelog

## 0.12.1 · Preview · 22 December 2026

- Index From, To and CC by address in the cached mailbox. Match names and domains on the same contact, with optional local interpretation for less structured questions.
- Display address filters and matching messages, including cached headers.
- Pin sidebar shortcuts, reorder rows and sections, delete saved AI searches and restore built-in views.
- Keep the sidebar layout in the local profile during settings imports.

## 0.12 · Source baseline · 22 December 2026

Imported the Windows x64 application and tests. The original package is kept separately.

- Added opt-in IMAP writes, pending change review, Sent copy checks and optional server draft copies in the original 0.12 release.
- Replaced the personalized signature, logos, account name and business labels with generic examples for the repository. New accounts start with blank server names. The Domino button still fills in provider settings.
- Users who relied on automatic embedding of bundled logos should preview their stored signature. Existing remote image URLs can require internet access. This import does not edit any local profile.
- Recorded the Python dependencies, locked the Node test dependencies and added a single command for the offline suites.

## 0.11 · Earlier changes included in 0.12

Improved draft recovery and attachment handling. Added submission history and backup controls. Earlier builds were distributed separately and have no individual commits here.
