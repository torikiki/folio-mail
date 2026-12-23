# Development guide

## From launch to inbox

1. `app/folio.py` opens the profile, handles single-instance startup on Windows and binds a loopback HTTP server to a random port. The launch URL carries a temporary session key in its fragment. Keep that URL out of logs.
2. `app/index.html` supplies styles, fonts and the application shell. `app/ui.js` reads the key, fetches state, renders the mailbox and handles user actions. The server checks host, origin and the session header on API calls.
3. `app/engine.py` owns the SQLite store, message parsing, IMAP retrieval and SMTP submission. `app/fast.py` handles incremental state. `app/mail_sync.py` tracks server writes. `app/watcher.py` reports mailbox changes.
4. `app/recovery.py` handles snapshots and delivery history. `app/transfer.py` imports and exports selected settings. Treat these exports as private.
5. `app/services.py` provides CalDAV, calendar parsing and the local Ollama client. `app/smart.py` and `app/askmail.py` implement search and mail questions.

### Contact lookup

`app/people_search.py` creates a derived SQLite index on the first contact search. Triggers enqueue inserted and changed message IDs. The next lookup drains queued IDs in batches of 500 using preview headers. Foreign keys remove index entries for deleted mail. Both the index and its queue live in the same profile as the cache. Local folder and account filters are checked at lookup time.

The local model can return structured contact fields. The parser accepts only values present in the question. SQL values are bound separately. The model never chooses SQL, message IDs or mailbox scope.

## Test a checkout

Use a clean virtual environment. From the repository root on Linux, run the following commands with Node 22+ and OpenSSL installed.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --ignore-scripts
.venv/bin/python tests/check.py
```

The Python tests use temporary stores, local network fixtures and simulated servers. The five Node suites cover selection, attachments, sync controls, follow-up matching and DOM integration with a temporary Python backend. Running the desktop application is a separate manual check.

## Release checks

- Inspect staged files for account details, message data, signatures, tokens and local paths. Review dependency and license changes.
- Exercise the clean checkout and confirm the installer or archive starts under a standard Windows user. Build packages from a clean directory with the runtime, dependency metadata and licenses included.
- Use disposable accounts for end-to-end testing. Check incoming sync, draft reopen, attachment downloads and a single confirmed submission. Investigate uncertain delivery before retrying.
- Verify backups with a separate test profile. Check upgrade and recovery before relying on a new version.
- Document the tested versions, failures and outstanding Windows checks in the release notes.

## Maintainer release checklist

- Inspect the reachable history, author details, issues, pull requests, tags, release assets, Actions logs and artifacts for private data. Check the permissions on any included third-party material.
- Require pull requests and the **Offline tests** status check on main. Block force pushes and deletion. Leave approval count at zero while there is only one maintainer. Check the rules again after changing visibility.
- After review and merge, run **Actions → Windows draft** on main. The workflow tests the checkout, verifies the embedded Python runtime against its published SHA-256, builds from an explicit list and creates an unpublished prerelease. For a local build run `python tools/package_windows.py` from a clean Windows x64 checkout using Python 3.14.11.
- Download the draft ZIP, compare its SHA-256 with the sidecar, inspect its contents and extract into a fresh folder. Verify **Start Folio Test.cmd**, import, search, draft persistence, dismissal, quit and restart. Complete the disposable-account checks above and check backup restoration.
- Record Windows results and known limitations in the draft before publishing. Update the version in the app, packaging script and workflow together for the next build.
