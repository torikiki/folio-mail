Folio 0.18.11 · Windows x64 · 1 January 2027

First launch

1. In your current version, use Settings > Backups and check the new backup.
   Wait for active sync and sends to finish. Use Settings > Quit Folio.
2. Extract the entire ZIP into a new permanent folder. Keep Folio.exe with
   its app, native, vendor and runtime folders. This portable build is
   unsigned and needs Microsoft Edge WebView2 Runtime on Windows x64.
3. For an isolated trial, double-click Start Folio Test.cmd. Look for
   Folio TEST. This profile is separate and persistent. It has network
   access, so use synthetic messages. Two sample emails are in docs/samples.
   Use Settings > Import .eml to try them. Quit from Settings when done.
4. Open Folio.exe for your existing profile. The cache and account settings
   stay in %LOCALAPPDATA%\Folio. The test profile uses Folio-Test instead.
   The app may resume syncing unlocked accounts and pending server actions.

Updating Folio
Open Settings and choose Update. Folio asks GitHub for the latest version.
Choose Update and restart to install it. Folio checks the download, makes a
backup, closes, replaces its program files and opens again. The previous
version stays in the _previous folder until the next update. If the new
version does not open within two minutes, the previous one comes back.
Folio contacts GitHub only when you choose Update. If Folio is in a folder
that Windows protects, such as Program Files, move it to Documents first.
If an update is interrupted, for example by a power cut, extract the ZIP
from GitHub again. Your mail and settings are stored in another place.
If version 0.18.10 or earlier reports operating system error 183, quit
Folio and delete the update folder in %LOCALAPPDATA%\Folio and the
_previous folder next to Folio.exe. Then update again.

Gmail, iCloud and calendars
In Settings > Accounts > Connect account, choose Gmail or Apple iCloud and
follow the steps shown. Both need an app password, not your normal password.
Outlook.com mail cannot be added, because Microsoft requires its own sign-in.
In Settings > Calendars, add a Google or Microsoft calendar with its private
link. These are read-only and can appear with a delay set by the provider.
iCloud calendars and those of your mail provider also accept changes. Click
a day or New event. To invite people, enter their addresses under Guests.
They get an email when you save, move or delete the event. Only the organiser
can change an event with guests. Folio cannot move repeating events, or
change repeating events that have guests.
Anyone who has a private link can read that calendar. To cancel it, reset the link
in Google Calendar or stop publishing it in Outlook.

Account names and images

In Settings > Accounts, choose a mailbox. Account name is the label in
Folio. From name is the name sent with your email address. Check the
preview, then choose Test & save. Leave From name blank to send just
your address. Existing labels stay private.

Settings pages have a Back button in the header. Use it to return to
the parent page. Save any edits you want to keep before going back.

Folio blocks external HTTPS images until you choose Load external images
in a message. These requests can reveal when you open mail. In Settings,
turn on Load external images automatically to load them whenever you
open a message.

Settings > Company icons shows website icons instead of initials. It is off
by default. Folio asks the sender's main website once and keeps the icon on
this computer. The website can see your IP address. Personal addresses,
trash, junk folders and search results are never looked up. An icon does not
prove that an email is genuine.

Newsletters and other designed mail keep their layout. In the dark theme,
Folio darkens the page and lightens the text. Photos stay as they are. If
something is hard to read, choose More actions > Original colours for that
message. Simple view shows it in the Folio style instead.

Open Contacts and choose a person to see all mail from them and to them,
from every folder except Trash and Drafts.

The </> button above a message shows its source. HTML is the page itself.
Full message adds the headers and is read from your mail server.

Desktop controls

Closing or minimising the window keeps the mail engine in the Windows tray.
Click the tray icon or launch Folio.exe again to reopen it. Use Settings >
Quit Folio or right-click the tray icon to exit. Close the composer and let
sync finish first. Window position and size are saved on normal shutdown.

Settings > Desktop settings controls count-only tray notifications and
optional launch at Windows sign-in. Startup is off by default. It opens
Folio in the tray. Turn it off before moving or replacing the folder.
Notifications are for newly downloaded unread Inbox mail dated within
15 minutes. Windows notification preferences can suppress them. The tray
refreshes unlocked IMAP mailboxes approximately every two minutes.

If the desktop host fails, install or repair Microsoft Edge WebView2 Runtime
from https://developer.microsoft.com/microsoft-edge/webview2/ or use
Start Folio Browser.cmd for your existing mail. Start Folio Browser Test.cmd
opens the test profile in browser mode. Quit the active instance first.

Backups

Folio makes a small backup once a day while it runs and keeps the latest two.
It holds what your mail server does not: accounts, settings, drafts, imported
mail, labels, follow-ups and other changes made in Folio. Synced mail is left
out because Folio can download it again. In Settings > Backups, you can
include all synced mail, choose another folder or keep one or seven copies.
Another drive also protects against a disk failure. If that drive is not
connected, Folio shows a warning and tries again every hour. Each profile
needs its own folder. Earlier copies stay where they were until you delete
them. Backups contain private data, so avoid shared and cloud folders.

To restore a backup, choose Settings > Quit Folio. Open %LOCALAPPDATA%\Folio
and move mail.db, mail.db-wal and mail.db-shm to another folder. Copy the
backup there and rename it mail.db. Then open Folio and sync. Your mail
downloads again and gets its labels and follow-ups back, unless it was moved
or deleted on the server in the meantime. Two-way sync is off after a
restore. Check your accounts before turning it on again.

Follow-ups

Choose Needs attention on a received message or Track reply on a sent one.
You can also right-click an email. Choose Mark done to clear it. In either
list, use the checkmark or D for dismissal with Undo. Shift-click or Ctrl-click
to dismiss more than one. Tracking does not change read status or flags.
Automatic guesses from old versions disappear. Explicit choices and
dismissals remain local. New mail never adds or removes a task by itself.
Trashed, snoozed and draft messages stay out of these lists.

Add a due date from the message header. The lists then show overdue items
first. Mark done also clears the date. The desktop app sends one count-only
notification a day from 9:00 for items due tomorrow, today or overdue and
for suggestions to check. Folio must be open or in the tray. Turn it off
under Settings > Desktop settings. Snoozed mail that returns to the inbox
is announced with the new mail notifications.

Today, at the top of the sidebar, brings together overdue items, items due
today or tomorrow, tracked mail that got a reply, follow-ups without a date,
requests without an answer after three days and today's calendar events.

If you promise something in an email you sent, open More actions and choose
I promised something. It appears in Needs attention with the other tasks.

Imported .eml files are stored on this computer and appear in All accounts.

Optional AI review

Set an installed local Ollama model under Settings > Local AI. An example
is qwen3.5:9b. In either follow-up list, choose Review with AI and how many
days to look back (14 by default), or check tracked items. You can also
right-click a single email.
Folio uses the selected account scope and reviews one conversation at a
time, newest first. You can stop and continue. Closing stops further checks
after the current request and keeps the suggestions already found. Mail that
was already checked is left out unless you choose to check it again.

Automatic suggestions are off by default. Turn on the background check in
Settings > Local AI or in a follow-up list. Folio then reviews Inbox and
Sent mail from the last seven days, one message at a time, while it is open
or in the tray. It skips newsletters, automatic replies and muted mail,
pauses during sync and while you use AI, and remembers what it checked.
In sent mail it looks for requests and for promises you made.
Suggestions wait in the follow-up lists. Correct the due date if needed,
then add or skip. Tracked items are checked again when a newer message
arrives in the conversation, and Folio may suggest marking them done.

Folio asks Ollama on 127.0.0.1:11434 to consider the subject, participants,
dates and up to 3,500 characters of the target plus excerpts of up to four
messages linked by reply headers. Attachments are excluded. Review requires
a downloaded model with local metadata and structured output support.
Review the quoted text and explanation before accepting a change. A quote
match verifies the words only. Missing headers, partial sync and shortened
text can affect the decision. Skip leaves the message unchanged. A due
date appears only when its words are in the message. The model
cannot send mail, change folders or approve its own suggestions.

Search by meaning

Ask mail normally finds emails that contain your words. Search by meaning
also finds emails that say the same thing in other words or in the other
language, such as "who told me the goods would be late?". Turn it on in
Settings > Local AI and choose Download search model. Ollama then downloads
embeddinggemma (about 620 MB). Folio reads your downloaded mail once in the
background, newest first, and pauses during sync and while you use AI. You
can search before it has finished.
Best matches come first, and the lower ones may be unrelated. Choose All
words for exact words only. Dates, "unread" and sender filters still apply.
With a model for answers, Folio also searches with a translation of your
question. AI then picks the emails that answer it from the eight best matches
and quotes them. Folio takes the sender and date from the email itself and
shows a quote only if it is really there. AI can still miss an email, so check
the list too. Attachments and emails that are not fully
downloaded are not searched. Quoted text counts only for its own email.
The index is search.db in the Folio folder. It is not in backups. You can
delete it while Folio is closed, and Folio builds it again.

AI replies, summaries and polishing

Draft reply opens a small box where you can say what the reply should tell
the sender. Leave it empty to let the model suggest an answer. It receives
your name and address, your instructions, up to 9,000 characters of the open
email and excerpts of up to nine earlier messages, with sender and date.
Attachments are listed by name only. Folio tells you when a conversation was
too long to read in full. The result opens as a normal draft. Check it before
sending: a model can misread an email. Facts it does not have are marked [?].
Polish works on the text above your signature, up to 12,000 characters, and
asks before it replaces anything.

Testing and limitations

Tested with synthetic mail, temporary SQLite profiles, simulated servers,
mocked desktop callbacks and simulated AI responses on Linux. Windows
launch, notifications, live accounts and real model accuracy still need
testing. No installer or code signing in this build.

Licence

Copyright © 2026 Massimiliano Caudullo. See LICENSE for the Folio
Source-Available License, including the Commons Clause condition.
See NOTICE for third-party software and its separate terms.
