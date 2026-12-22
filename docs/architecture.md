# Development guide

## From launch to inbox

1. `app/folio.py` opens the profile, handles single-instance startup on Windows and binds a loopback HTTP server to a random port. The launch URL carries a temporary session key in its fragment. Keep that URL out of logs.
2. `app/index.html` supplies styles, fonts and the application shell. `app/ui.js` reads the key, fetches state, renders the mailbox and handles user actions. The server checks host, origin and the session header on API calls.
3. `app/engine.py` owns the SQLite store, message parsing, IMAP retrieval and SMTP submission. `app/fast.py` handles incremental state. `app/mail_sync.py` tracks server writes. `app/watcher.py` reports mailbox changes.
4. `app/recovery.py` handles snapshots and delivery history. `app/transfer.py` imports and exports selected settings. Treat these exports as private.
5. `app/services.py` provides CalDAV, calendar parsing and the local Ollama client. `app/smart.py` and `app/askmail.py` implement search and mail questions.

## Test a checkout

Use a clean virtual environment. From the repository root on Linux, run the following commands with Node 22+ and OpenSSL installed.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --ignore-scripts
.venv/bin/python tests/check.py
```

The Python tests use temporary stores, local network fixtures and simulated servers. The four Node suites cover selection, attachments, sync controls and DOM integration with a temporary Python backend. Running the desktop application is a separate manual check.

## Release checks

- Inspect staged files for account details, message data, signatures, tokens and local paths. Review dependency and license changes.
- Exercise the clean checkout and confirm the installer or archive starts under a standard Windows user. Build packages from a clean directory with the runtime, dependency metadata and licenses included.
- Use disposable accounts for end-to-end testing. Check incoming sync, draft reopen, attachment downloads and a single confirmed submission. Investigate uncertain delivery before retrying.
- Verify backups with a separate test profile. Check upgrade and recovery before relying on a new version.
- Document the tested versions, failures and outstanding Windows checks in the release notes.
