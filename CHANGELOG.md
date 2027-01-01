# Changelog

## Folio 0.18.12 · 1 January 2027

- Quit Folio and Update and restart now work during a sync. Folio finishes the change it is sending to the mail
  server, stops, and fetches the rest of the mail at the next sync. Before, a long first sync blocked both.

## Folio 0.18.11 · 1 January 2027

- Updating from Settings no longer stops with operating system error 183 when the Folio folder, or a part of it, is
  marked read-only, as OneDrive does. If an earlier version shows this error, README.txt explains what to delete.

## Folio 0.18.10 · 1 January 2027

- Choose a person in Contacts to see all mail from them and to them in one list, from every folder except Trash
  and Drafts. The list replaces the People view, which only grouped the inbox by sender.
- In the dark theme, newsletters, invoices and other designed mail are dark too. Photos and bright buttons stay as
  they are. Choose More actions > Original colours to see one message as it was designed.

## Folio 0.18.9 · 31 December 2026

- Search Contacts by name or address. Accents do not matter. The list leaves out newsletters and automated
  senders, unless you have written to them.
- The People view leaves out more automated mail, such as automatic replies, delivery failures, alerts and
  Italian notifiche or non-rispondere addresses.

## Folio 0.18.8 · 30 December 2026

- Invite guests to calendar events. Guests get an email when you save, move or delete the event. Calendar servers
  that send invitations themselves do so. For the others, Folio sends the email from the account of the calendar.
- Scroll the calendar with the mouse wheel. It is one continuous list of weeks, and busy days grow to show everything.
- Cancelled events are marked as cancelled.

## Folio 0.18.7 · 29 December 2026

- Update Folio from Settings. Choose Update, and Folio downloads the new version from GitHub, checks it, makes a
  backup and restarts. If the new version does not open, the previous one comes back.
- Add, change and delete events in iCloud calendars and in the calendars of your mail provider. Click a day or
  New event. Repeating events: change the text or delete the series. Events with guests stay read-only, because
  changes would send messages to the guests.
- If an event was changed on another device in the meantime, Folio tells you instead of overwriting it.

## Folio 0.18.6 · 29 December 2026

- The inbox and folders scroll as one continuous list. There are no more pages.
- Connect Gmail or Apple iCloud Mail in Settings > Accounts. Folio fills in the servers and shows how to create
  the app password that Google and Apple require. iCloud calendars are found automatically.
- Gmail: Archive shows only archived mail, not a second copy of all mail, and sent mail is not stored twice.
- Add a Google or Microsoft calendar in Settings > Calendars with its private link. Events are read-only.
  The link is stored with Windows account protection and is left out of exported settings.

## Folio 0.18.5 · 29 December 2026

- Search by meaning in Ask mail, in Italian and English. Describe what an email said, without its words or its
  sender, and see the best matches first. AI can then pick the emails that answer
  your question. Folio adds the sender and date and checks each quote. Turn it on in Settings >
  Local AI. It needs a second, small Ollama model and reads your downloaded mail once in the background.
- Draft reply asks what you want to say, for example "Yes, but only from Tuesday". It is optional. AI now also
  knows who you are, who wrote each message and when, and answers in the language of the email.
- AI marks facts that only you know with [?]. Folio warns you if one is still there when you send.
- Polish changes only the text you wrote. The signature and quoted mail stay as they are.
- Long emails are no longer cut without notice. Folio tells you when AI did not read the whole conversation,
  and never replaces a draft with an unfinished answer.

## Folio 0.18.4 · 29 December 2026

- Daily backups are much smaller. They hold what your mail server does not: settings, drafts, imported mail,
  labels and follow-ups. Synced mail downloads again after a restore. Turn on Include all synced mail to keep
  full copies, for example of mail that is deleted from the server.
- Choose where backups are kept in Settings > Backups, and whether to keep the latest 1, 2 or 7 daily
  copies. Folio warns when the chosen drive is not connected. README.txt explains how to restore a copy.
- Sender avatars are slightly smaller. Conversations and the emails inside them now show them too.

## Folio 0.18.3 · 29 December 2026

- Unread mail stands out: bold sender and subject on a tinted row. Read mail uses lighter, regular text.
- Right-click a folder and choose Mark all as read, with or without its subfolders. The open folder has
  the same button above its list. Undo is available for eight seconds. Two-way accounts also update
  the server.
- Icons, avatars and headings are smaller. Icons follow the text size chosen in Settings.

## Folio 0.18.2 · 29 December 2026

- Choose from four text sizes in Settings: Extra small, Small, Standard and Large. The first three are
  smaller than in 0.18.1. Large matches the old Standard. Newsletters keep their original text size.

## Folio 0.18.1 · 29 December 2026

- Updated both themes with clearer unread, selection and focus states.
- Increased the type scale for messages and previews. Adjust type size and density separately in Settings.
- Refined spacing for accounts, folders, attachments and actions. Reply controls adapt to the reading pane width.

## Folio 0.18.0 · 28 December 2026

- Press Ctrl+Enter in the composer to send.
- Send and Ctrl+Enter submit an email at once, without a review step. Folio asks first only when the
  text or subject mentions an attachment and no file is attached. The check covers more Italian and
  English wording and ignores quoted mail and your signature.
- Sending while a draft is being saved waits for the save instead of asking you to try again.
- Mail folders in the sidebar show their unread count. A collapsed folder includes its subfolders.

## Folio 0.17.0 · 25 December 2026

- Today, Needs attention and Waiting for reply lead the sidebar. Unread, Flagged, People, Newsletters
  and Attachments fold away under More views. Views you made stay visible.
- Sent mail shows names and proper initials instead of raw addresses.
- Today and lists with due dates show the date of older mail, not just the time.
- Archive, Delete and other sorting actions are at the top of an email. Reply, Reply all, Forward and
  Draft reply are at the bottom. Nothing appears twice.
- The follow-up box is one line.
- Turn on Company icons in Settings to show website icons next to company mail. Off by default.
- The sparkle icon marks only buttons that use AI.

## Folio 0.16.1 · 25 December 2026

- Show newsletters and other designed mail with their own fonts, colours and layout. Scripts stay
  off, and external images stay blocked until you allow them.
- Switch one message between Original design and Simple view in More actions.
- View, copy or save the source of an email with the </> button.
- Hide the invisible preview line that newsletters put at the top.
- Stay in All accounts after importing .eml files.

## Folio 0.16.0 · 25 December 2026

- Open Today at the top of the sidebar for overdue and due items, replies that arrived, requests
  without an answer after three days and today's calendar events.
- AI review and background checks also look for promises in mail you sent, with their deadlines.
  Accepted promises appear in Needs attention. You can also add one by hand.
- Remove Local from the mailbox menu. Imported mail stays under All accounts.
- Reply to imported mail from a connected account.

## Folio 0.15.1 · 25 December 2026

- AI Smart Views open in the mail list, like any other view. Summaries link to their emails.
- Choose how many days Review with AI looks back. The default is 14. There is no longer a limit
  of eight conversations, and you can stop and continue.
- One unusable AI answer no longer stops a review.
- Confirmations appear in a small window next to your click instead of a browser dialog.
- Quit without the "could not start or lost its desktop window" error.

## Folio 0.15.0 · 25 December 2026

- Follow-ups can have a due date. Overdue items come first, and the desktop app sends one count-only reminder a day.
- Optional background checks with a local Ollama model suggest follow-ups and due dates from new mail. They are off by default and change nothing without approval.
- AI review remembers what it checked, and suggestions stay until you add or skip them.
- Snoozed mail that returns to the inbox now triggers a notification.
- Block external images by default. With automatic loading on, images now wait until you
  open a message. Mail that Folio selects by itself no longer contacts the sender.
- Keep every recipient in Reply all, including addresses that contain your own.
- Show multi-day calendar events on each day, and use the computer's time zone.
- Ask for a password check only when sign-in fails, not after other IMAP errors.

## Folio 0.14.0 · 24 December 2026

- Adopt the Folio Source-Available License for original project code and documentation.
  Include the full terms and third-party notices in the Windows ZIP.

- Set a private account label and an optional From name for each mailbox.
  Preview the outgoing identity when editing the account, composing or confirming a send.
- Use Back in Settings to return to the previous level.
- Load external HTTPS images automatically with a switch for per-message approval.

## Folio 0.13.1 · Windows desktop preview · 24 December 2026

- A short ripple follows clicks in the sidebar, mode switcher and message list.
  The accent moves between selections and respects reduced motion.
- Selected messages have a brighter background in dark mode, a darker one
  in light mode and a contrasting edge in both.
- Opening a new conversation or selecting another email folds the previous
  conversation. Messages in a multi-selection remain visible.

## Folio 0.13.0 · Windows desktop preview

- Open Folio.exe in a Win32 window with WebView2 and an opt-in startup setting.
- Keep unlocked mailboxes syncing when hidden. Show count-only tray alerts.
- Retain the browser launcher and separate test profile.
- Replace follow-up inference with explicit choices. Show a one-click control in the reader.
- Add optional local AI review of recent mail, tracked items or one message with explicit approval.
- Keep automatic message previews compact. Load longer excerpts only when requested.

## 0.13.0-alpha.1 · Unreleased

Contributor preview of the 0.12.3 engine and UI. Adds setup, contribution and security guides, a fictional mailbox screenshot and Windows packaging instructions. The browser launcher remains in place.

## 0.12.3 · Preview · 22 December 2026

- Resolve linked replies across cached folders, account for clock differences and consolidate repeated Sent entries. Fall back to the correspondent and subject for replies with missing headers.
- Use the IMAP Answered flag for automatic Needs attention suggestions. Older CONDSTORE caches refresh their flag metadata once.
- Dismiss one or several messages in either view with a checkmark, Dismiss or D. Undo immediately or restore from the original message. Dismissal stays local.
- Tested with synthetic mail on Linux using Python 3.12 and Node 24, including SQLite and a simulated IMAP server. Windows launch and live mailbox behavior still need verification.

## 0.12.2 · Preview · 22 December 2026

- Reconnect for interrupted folder scans and show the failing folder and stage. Reuse a healthy connection for later reads.
- Add an optional UIDPLUS fallback with a persistent attempt record and targeted source removal. Native MOVE remains preferred.
- Show the source and destination in Pending sync and offer Keep local for individual folder moves.
- Checked with Python 3.12.16 and Node 24.24.0 on Linux using simulated accounts. Windows runtime startup and live provider behavior remain unverified.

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
