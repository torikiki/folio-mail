# Folio roadmap

These are proposed milestones. Dates depend on the results of Windows testing.

## 0.13.0-alpha.1 · Contributor preview

- [x] Combine contact lookup, sidebar controls, sync recovery and follow-up dismissal.
- [x] Document the isolated test profile and add synthetic inbox imagery.
- [ ] Verify the Windows archive, backup restoration and upgrade with a disposable profile.
- [ ] Choose a project licence and clarify terms for external patches.

## 0.13 · Standalone desktop window

- [ ] Prototype a Rust host using WebView2. Measure startup time and memory against the current launcher. Keep the session key out of command lines and logs.
- [ ] Separate the Windows host from the browser launcher. Keep the existing mail engine and web interface.
- [ ] Launch one Folio.exe window with a taskbar icon, no visible console and no separate browser. Detect a missing WebView2 runtime and show recovery instructions.
- [ ] Keep the application window on its own loopback origin. Open external links in the system browser and handle attachments through explicit file actions.
- [ ] Reopen the existing window on a second launch. Check exit, unsaved drafts and pending sync before shutting down.
- [ ] Test with an isolated profile before testing an upgrade on a backed-up profile. Verify accounts, local signatures, drafts, attachments and sync settings.

## 0.14 · Background operation

Define close versus quit behavior. Add optional tray sync, notifications with private previews and launch at sign-in.

## 0.15 · Windows distribution

Package the app, verify signed updates and add optional default mail handler registration. Check rollback and profile compatibility.

## 0.16 · Large mailboxes

Use a synthetic 50,000-message fixture. Measure startup, search, scroll latency, memory and disk usage. Exercise interrupted sync, offline use and recovery.

## 1.0 · Daily use

Complete sustained Windows testing, backup restoration and upgrade checks. Record known limitations before release.
