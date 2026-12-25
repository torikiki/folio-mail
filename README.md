# Folio Mail

Folio is a Windows email client with a local SQLite mailbox and optional AI assistance through Ollama. Search by name and domain, see which conversations still need a reply, and keep drafts and follow-ups in one place.

![Folio reading a fictional message about exhibition posters, with the inbox and follow-up views on the left](docs/inbox.png)

**Folio 0.17.0** opens in a native Windows window using WebView2. Track follow-ups with due dates, or let a local model suggest them for your approval. The browser launchers remain available.

[Windows guide](README.txt) · [Feature notes](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

## Try it on Windows

1. **[Windows x64 releases](https://github.com/torikiki/folio-mail/releases)**. Download the Folio 0.17.0 Windows ZIP from the release assets. The automatically generated source archives omit the portable runtime.
2. Extract the entire archive. Start **Start Folio Test.cmd** and check for **Folio TEST**. Import a fictional EML file. The test profile persists between sessions and can still access the network.
3. Try **Ctrl+Shift+K** to find a contact in English or Italian. Select a follow-up and press **D** to dismiss it locally. Undo is available for eight seconds.
4. Choose **Settings → Quit Folio** before switching versions. Back up your regular profile before using **Start Folio.cmd**. Use the test profile before connecting a live mailbox.

## Mail and calendar

**Settings → Accounts** separates your private account label from the optional **From name** sent to recipients. Leaving From name blank sends just the address. Use **Back** to return to the parent settings page.

External HTTPS images stay blocked until you choose **Load external images** in a message, because image requests can reveal when you open mail. Turn on **Load external images automatically** in Settings to load them whenever you open a message.

Newsletters keep their original design. Use **</>** above a message to view, copy or save its source.

- Connect IMAP accounts, send over SMTP, import EML files and search cached mail.
- Opt in to two-way sync for flags, read state and folder moves. Server draft copies have a separate switch.
- Review pending changes, delivery history and local backups.
- Start with Today, which gathers due items, unanswered requests and calendar events.
- Track follow-ups and promises with due dates and a daily reminder. Optional background checks with a local model suggest what to follow up. You approve every change.
- Read CalDAV calendars and use optional local Ollama models for mail questions and writing assistance.

## Run from source

Folio supports **--test-profile**. The command below uses a separate persistent database, backups and instance lock in `%LOCALAPPDATA%\Folio-Test`. Look for **Folio TEST** in the header. Use synthetic mail only. Network access still works, so any real accounts added here could send or sync live mail. Omitting the flag opens the regular profile.

From PowerShell in a fresh checkout, use Python 3.12 and Node 22 or later. The tests also need OpenSSL on PATH. The bundled Windows release originally used Python 3.14.11.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci --ignore-scripts
.\.venv\Scripts\python.exe tests/check.py
.\.venv\Scripts\python.exe -B app/folio.py --test-profile
```

For offline exploration, choose **Import .eml** and use synthetic mail. To exit, choose **Settings → Quit Folio**. The Node packages support tests only. The Windows ZIP includes its own runtime and vendor directory for **Start Folio.cmd**. Those directories are excluded from Git, so use the Python command above in a checkout.

## Get involved

[Report a bug or suggest a feature](https://github.com/torikiki/folio-mail/issues/new/choose). Read the [contribution guide](CONTRIBUTING.md) and [architecture notes](docs/architecture.md) before proposing changes. For sensitive reports see [SECURITY.md](SECURITY.md).

## Private data

The Windows profile lives in `%LOCALAPPDATA%\Folio`. The mail database and backups contain readable mail. Keep them outside the checkout. Never attach a real database, exported settings, signature, launch URL, unredacted screenshot or message to an issue. Use fictional addresses under `.test` for fixtures.

## Licence

Copyright © 2026 Massimiliano Caudullo.

Folio’s original code and documentation use the [Folio Source-Available License](LICENSE). It combines the Apache 2.0 base terms with the Commons Clause v1.0 restriction. Both parts apply together.

You can use Folio at home or at work, modify it and share free copies under these terms. Selling Folio, rebranding it for resale or charging for a service that derives its value entirely or substantially from Folio requires separate permission. For a product that builds on Folio, the deciding factor is where the value comes from. The amount of code changed alone does not determine permission.

See [NOTICE](NOTICE) for third-party components, which retain their own terms.

Inter and Lucide credits and license text are preserved in [app/index.html](app/index.html).
