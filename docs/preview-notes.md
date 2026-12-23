# Preview features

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
