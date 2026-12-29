# Development guide

## From launch to inbox

1. `app/folio.py` opens the profile, handles single-instance startup on Windows and binds a loopback HTTP server to a random port. The launch URL carries a temporary session key in its fragment. Keep that URL out of logs.
2. `app/index.html` supplies styles, fonts and the application shell. `app/ui.js` reads the key, fetches state, renders the mailbox and handles user actions. The server checks host, origin and the session header on API calls.
3. `app/engine.py` owns the SQLite store, message parsing, IMAP retrieval and SMTP submission. `app/fast.py` handles incremental state. `app/mail_sync.py` tracks server writes. `app/watcher.py` reports mailbox changes.
4. `app/recovery.py` handles snapshots and delivery history. `app/transfer.py` imports and exports selected settings. Treat these exports as private.
5. `app/review.py` asks local Ollama about one conversation. `app/assistant.py` runs these reviews in the background when enabled. `app/duedates.py` reads English and Italian deadlines. `app/reminders.py` counts due items and wakes snoozed mail.
6. `app/services.py` provides CalDAV, private calendar links (stored like passwords), calendar parsing and the local Ollama client. `app/meaning.py` indexes mail for search by meaning in `search.db`, which can be rebuilt and is not backed up. `app/writing.py` builds the requests for summaries, reply drafts and polishing. `app/smart.py` and `app/askmail.py` implement search and mail questions. `app/events.py` writes CalDAV events, protected by the server's version marks. `app/update.py` installs releases from GitHub with a helper that runs outside the program folder.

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

The Python tests use temporary stores, local network fixtures and simulated servers. The five Node suites cover selection, attachments, sync controls, tracking, due dates and AI approval and DOM integration with a temporary Python backend. Running the desktop application is a separate manual check.

## Release checks

- Inspect staged files for account details, message data, signatures, tokens and local paths. Review dependency and license changes.
- Exercise the clean checkout and confirm the installer or archive starts under a standard Windows user. Build packages from a clean directory with the runtime, dependency metadata and licenses included.
- Use disposable accounts for end-to-end testing. Check incoming sync, draft reopen, attachment downloads and a single confirmed submission. Investigate uncertain delivery before retrying.
- Verify backups with a separate test profile. Check upgrade and recovery before relying on a new version.
- Document the tested versions, failures and outstanding Windows checks in the release notes.

## Desktop host

Folio.exe uses a GUI launcher from distlib 0.4.4 and a small Python entry point.
The launcher resolves runtime/pythonw.exe relative to its own directory.
The host in app/desktop.py uses Win32 and WebView2 in a single-threaded apartment.
app/launch.py opens the same locked profile and loopback server as app/folio.py.
The background worker runs separately from the native message loop.
The native code registers a current-user Run entry only when explicitly enabled.

Rebuild the GUI launcher using native/build_launcher.py with pip's vendored
distlib 0.4.4 and ImageMagick 6. The code creates the icon and updates the
launcher resources. Preserve the license files under native.
The x64 Microsoft WebView2Loader.dll came from r0x0r/pywebview at
webview/lib/runtimes/win-x64/native/WebView2Loader.dll, Git blob
ff8b1773d7c9e466f505581917c8dbae354f3416, SHA-256
aab9cedc175f7c4173a864e4d8b5708ccde7a2bd5fd07ea7365e85944e6aaff3.
The WebView2 browser runtime is installed separately.

## Tracking

Only needs, promise or trackReply set to true in the local message state can add
a task. Dismissed messages remain hidden. Historical waiting flags are
ignored. Header references supply context for review. The review endpoint
is read-only and accepts at most five message IDs from a single account.
The same local update as a manual click is used only after explicit approval.

The background worker is off by default and runs one review at a time. It
writes only to the suggestion table, which also records what was checked,
skipped or accepted. The due date is a local calendar day in the message
state. A model date is kept only when the quoted deadline is in the message,
and Folio's own reading of those words takes priority. Reminders contain
counts, never message text.

## Designed mail

`formatted` reduces ordinary HTML mail to a small safe subset in the Folio style. Mail with nested
tables and its own colours or responsive styles goes to `mailPage` instead. It is shown in an iframe
with `sandbox="allow-same-origin"`: scripts, forms and popups are off, and Folio can still measure the
height and handle links. The frame has its own policy, which allows images from HTTPS only after consent.
