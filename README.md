# Folio Mail

AI-powered desktop email client for Windows. This private repository starts with the **0.12 source**. This version displays the inbox in a browser window. The planned 0.13 desktop host will give Folio its own window.

[Windows user guide](docs/windows-0.12.txt) · [Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md)

## 0.12.3 Windows preview

**Waiting for reply** shows one outstanding sent message per linked conversation. Sync Inbox, Sent and any folders where you keep replies. Folio uses cached reply headers across folders. When headers are missing it looks for a reply prefix, matching subject and matching email address in the same mailbox within 60 days. **Needs attention** also checks the IMAP Answered flag. The first sync refreshes flag metadata for older caches.

In either view, click a row’s checkmark, press **D**, or choose **Dismiss** in the reader or selection menu. Shift-click or Ctrl-click to select multiple messages. Dismissal stays local and leaves new messages eligible. Use **Undo** within eight seconds or open the original message and choose **More actions → Undo dismissal**.

## 0.12.2 Windows preview

Folio retries an interrupted folder scan once on a fresh connection. If the
folder still fails, Sync activity identifies the stage and error. A failed
download can resume from cached mail on the next sync.

Review Settings > Pending sync. Keep local preserves the folder change in
Folio only. Cancel change restores the last known server state. Neither
option reverses changes already made on the server.

For a server with UIDPLUS but no MOVE, you can enable Use verified moves
under Settings > Accounts > your account > Two-way IMAP sync. The option
starts off. Review pending moves first, including Trash. Enabling this
option applies to queued and future moves. The list shows up to 100 changes.

Folio checks the destination folder identity, the specific UID returned
by the server and the message size. It rechecks the source folder and
message before removing just that original. This takes several steps.
An interruption may leave two copies. If a move is uncertain, check both
folders in webmail before clearing it. Without either extension, choose
Keep local or Cancel change and make any server move in webmail.

## 0.12.1 Windows preview

Press **Ctrl+Shift+K** and ask “Find Mia at Example” or “Trova Mia di Example”. Select a matching address to see its messages across From, To and CC. The first lookup builds a local SQLite index. The index refreshes when mail changes. Straightforward contact searches run without a model. More complex contact questions can use a configured local Ollama model.

Right-click sidebar items to pin, move or remove an AI Smart View. Drag rows among siblings or drag headings to reorder groups. Pins stay at the top. Sidebar settings persist locally. Removing a view leaves mail untouched.

## What works in 0.12

- Connect IMAP accounts, send over SMTP, import EML files and search cached mail.
- Opt in to two-way sync for flags, read state and folder moves. Server draft copies have a separate switch.
- Review pending changes, delivery history and local backups.
- Read CalDAV calendars and use optional local Ollama models for mail questions and writing assistance.

## Run from source

This development branch supports **--test-profile**. The command below uses a separate persistent database, backups and instance lock in `%LOCALAPPDATA%\Folio-Test`. Look for **Folio TEST** in the header. Use synthetic mail only. Network access still works, so any real accounts added here could send or sync live mail. Omitting the flag opens the regular profile.

From PowerShell in a fresh checkout, use Python 3.12 and Node 22 or later. The tests also need OpenSSL on PATH. The bundled Windows release originally used Python 3.14.11.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci --ignore-scripts
.\.venv\Scripts\python.exe tests/check.py
.\.venv\Scripts\python.exe -B app/folio.py --test-profile
```

For offline exploration, choose **Import .eml** and use synthetic mail. To exit, choose **Settings → Quit Folio**. The Node packages support tests only. The Windows ZIP includes its own runtime and vendor directory for **Start Folio.cmd**. Those directories are excluded from Git, so use the Python command above in a checkout.

## Working on Folio

Keep `main` as the reviewed baseline. Start small feature branches from `develop`, run the checks and open a pull request against `develop`. Review the combined changes before merging to `main`. See [the development guide](docs/architecture.md) for the release checks.

The original personalized distribution stays outside Git. Set up your own signature in **Settings → Accounts**. Choose the optional Domino preset or enter both server addresses yourself. Check the addresses before entering credentials.

## Private data

The Windows profile lives in `%LOCALAPPDATA%\Folio`. The mail database and backups contain readable mail. Keep them outside the checkout. Never attach a real database, exported settings, signature, launch URL, unredacted screenshot or message to an issue. Use fictional addresses under `.test` for fixtures.

Inter and Lucide credits and license text are preserved in [app/index.html](app/index.html).
