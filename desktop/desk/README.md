# Everyday work in SlurbOS

Use the [UEFI image](../../kernel/tests/README.md#hypervisor-sessions). Run `desktop` at the console. These steps use the SlurbOS desktop and its own keyboard, compositor and file permissions. [Windows and Linux apps](../README.md#windows-and-linux) have separate host adapters.

## Sign in and lock

A volume without accounts starts with a trusted console. To try separate users on a fresh volume, enter these commands. Follow the prompts for codes. On a disk the accounts are [saved](../permissions.md#saved-accounts-and-approvals) and the next boot starts locked. On a RAM disk they last for this boot. This is experimental code. Never use a real account password here.

```text
setowner op
adduser ana
lock
desktop
```

Select Ana with Up or Down, type her code and press Enter. The code field uses the physical US keys. Choose the writing keyboard for applications when prompted. Ctrl+G opens Apps.

* **L** locks an active session. Only that user can unlock it. A wrong code leaves the screen covered. Esc clears a partial code. A pending file choice waits for unlock.
* **Q** signs out. Close each app first so it can ask you to save. Signing out releases that user's grants and clipboard and starts a fresh sign-in screen. Esc at sign-in returns to a locked console.
* To leave the desktop while staying signed in, close all apps and press Esc on the empty workspace. See the [account limits](../permissions.md#limits-and-guarantees-of-this-build) before storing data on a disk.

[![Account selection and code prompt in the test guest](../examples/signin-welcome.png)](../examples/signin-welcome.png)

## Adjust the desktop

Open **Settings** with Ctrl+G then S. Select a page with its letter or the page buttons. Tab to a setting. Use Left and Right to adjust it or Enter to cycle the choices. Apply with **Ctrl+S**. **R** reloads the stored settings. Reset stages the defaults for review. The stored revision protects you from replacing a newer choice made in another window.

| Key | Page | What to try |
| --- | --- | --- |
| D | Display | Choose 100% through 200% in 25% steps. Try high contrast and the pointer-following 2× or 3× magnifier. Ctrl+Shift+M cycles the lens for this session. |
| I | Input | Change the pointer size, swap the primary button or open the [keyboard chooser](../text.md#choose-a-keyboard-in-slurbos). Ctrl+Space switches layouts. |
| A | Accessibility | Choose reader feedback and try [keyboard review](../reader/README.md). Ctrl+Shift+R toggles captions. |
| L | Region | Choose English or Portuguese for Settings. Select a 12-hour or 24-hour clock and an offset in 15-minute steps. |
| V | Devices | Inspect the current display and service availability. This build has no general audio output or network service. |

The interface scale applies to controls, icons and spacing together. Draw retains its document pixels and separate picture zoom. The lens magnifies a patch of the finished screen. The launcher, task list, panel, title bars and resize grips follow the chosen size. At larger scales the menu uses two columns and the panel shortens its labels.

| Display | Magnifier |
| --- | --- |
| [![Display page and size setting](../examples/settings-0-display.png)](../examples/settings-0-display.png) | [![The lens enlarges the area at the pointer](../examples/settings-0-zoom2.png)](../examples/settings-0-zoom2.png) |
| **Portuguese clock preview** | **Keyboard at 200%** |
| [![Clock adjustment in Portuguese](../examples/settings-0-clock.png)](../examples/settings-0-clock.png) | [![The compact layout chooser](../examples/settings-1-keyboard.png)](../examples/settings-1-keyboard.png) |

A signed-in user changes their own desktop. The operator can press **P** to edit the sign-in display and accessibility settings separately. Codes always use physical US keys. Test on a persistent volume to keep accounts and choices across boots.

The [loader](../../kernel/platform/x86_64/entry.asm) samples [UEFI time](https://uefi.org/specs/UEFI/2.10/08_Services_Runtime_Services.html#time-services) at startup. The clock advances with guest ticks. If the firmware supplies a zone, the desktop applies your offset to UTC. Otherwise Settings labels the adjustment **Clock offset** relative to the firmware clock. The guest has no automatic daylight saving rules or time synchronization.

## Review notifications

Use **Ctrl+G then N** or click **Alerts** on the panel. A bright dot shows unread results. Up and Down select a row. Enter dismisses that row, **C** clears the list and Esc returns to the app. The list and [Tasks](#recover-a-stalled-app) stay available when all four application slots are in use.

* Text and Terminal report saved documents, conflicts, failed saves and failed recovery writes. The terminal also reports a finished command after three seconds of work. Revoking access, stopping a stalled task and failed launches have their own entries.
* Routine results go to the list. Problems can also show a four-second banner. Click it to review notifications. In [Settings](#adjust-the-desktop) choose **Accessibility → Do not disturb** to suppress banners. Using the reader also keeps banners out of the caption area. The app still displays its own status.
* The compositor keeps up to 12 notices per desktop session. Lock hides them. Signing out or leaving the desktop clears them. Applications cannot put a filename, document contents or account code into a system notice. The [broker](../../kernel/core/broker.slurb) accepts a fixed set of events from each authorized role.

| Notifications at 100% | Quiet mode at 200% |
| --- | --- |
| [![Recent saves, revocation and recovery failure](../examples/alerts-history.png)](../examples/alerts-history.png) | [![Reviewing a failed save in quiet mode](../examples/alerts-large.png)](../examples/alerts-large.png) |
| **Apps at 200%** | **Tasks at 200%** |
| [![Larger menu with the keyboard shortcuts](../examples/alerts-apps.png)](../examples/alerts-apps.png) | [![Larger task list with CPU and memory columns](../examples/alerts-tasks.png)](../examples/alerts-tasks.png) |

## Launch an installed application

Press Ctrl+G then I or choose **Installed apps** on the [Apps menu](../examples/installed-menu.png). Select an application and press Enter. The list includes graphical entries in your Applications folder, shared Apps and personal pins. Console programs stay in Terminal. A new launch receives private settings and a connection to the display. It starts with no shared documents. Try the [installation walkthrough](../installation.md#opening-an-installed-window).

## Work with files

1. Enter `write first hello` and `write second next` at the signed-in console and run `desktop` again. Press Ctrl+G then F for **Files**. The list starts in your home. Choose a row with the arrow keys. Enter opens it, Backspace goes up a level, and Refresh picks up changes elsewhere. Ctrl+N creates a file and Ctrl+Shift+N creates a folder.
2. Open **first**. Text receives permission to edit this file until the tab closes. Select **Read only** before opening to prevent changes. Use **New window** to request a separate instance. An untouched initial blank tab gives way to the first file.
3. Press Ctrl+A, type `world` and press Ctrl+S. Press Ctrl+Shift+S and try the name `first`. The picker keeps the original file and asks for a different name. Enter `copy`. The tab now refers to that copy. Ctrl+O and Esc try the open dialog and cancel without changing the tab.
4. Open **Permissions** with Ctrl+G then P. Check the application, full resource name, read or edit right and duration. Select the entry for **copy**, choose Revoke and close Permissions. Type new text and try saving. The tab retains your edits. Use Save as and choose a fresh name such as `rescue`.
5. With just Files and Text open, press Ctrl+T to split them. Drag **second** into Text. It opens in a second tab. Use Ctrl+K to switch windows, or Tab and Enter to select a tab button. Copy and paste text between the tabs. Save and check the results with `cat first`, `cat copy`, `cat rescue` and `cat second` back at the console.

| Drop a document into Text | Revoke one file grant |
| --- | --- |
| [![Files and two tabs in Text](../examples/desk-drop.png)](../examples/desk-drop.png) | [![The user can revoke editing access to copy](../examples/desk-permissions.png)](../examples/desk-permissions.png) |

## Give an installed application access

1. Start **Permissions** with Ctrl+G then P. Choose **Add access** or press Ctrl+N. Select an installed program from your Applications folder, the shared Apps folder or your pins.
2. Find the file in your home. **Open** enters a folder. **Use folder** selects the whole folder, including future files below it. [Choose **Read** or **Edit**](../examples/access-choices.png). Read is selected at first. Tab enters the group. The arrow keys switch the selection.
3. Check the full names and scope on the review screen. Use **Next** for long names. Choose **Allow read** or **Allow edit** on the last page. Escape leaves the selection unchanged and gives the program no new access.
4. Select the entry and use **Revoke** to stop new requests. An approval stays until you revoke it, change the program or remove the file. On a RAM disk it ends with the boot. The regular [Open](#work-with-files) and [Save as](#save-a-drawing) pickers continue to share individual documents.

| Read one document | Read and edit a folder |
| --- | --- |
| [![The selected file and application](../examples/access-file.png)](../examples/access-file.png) | [![The folder review includes future files](../examples/access-folder.png)](../examples/access-folder.png) |

## Save a drawing

1. Start **Draw** with 1 in Apps. Sketch a line, press Ctrl+S, type `lake` and press Enter. The chooser suggests **Home / Drawings** and adds the `.sdraw` extension. Use **Up** to pick a different folder. Esc cancels without creating the suggested folder.
2. Try Ctrl+Shift+S. Leave the chooser open, switch back with Ctrl+K and add a mark. Switch back to the chooser and enter `bank`. The file contains the version you asked to save. The asterisk beside **bank.sdraw** means the newer mark still needs saving.
3. Ctrl+O opens a drawing in its own window. In Files, Enter on a `.sdraw`, `.png` or `.ppm` also starts Draw. **Read only** keeps the original intact. You can draw on the page and save with a fresh name. PNGs open with read access and Save asks for a new drawing.
4. If another window already saved changes, **File changed** offers Save As. An occupied name is refused. Esc leaves your edits in the window. Ctrl+E exports the visible layers to a new PNG and leaves the document open.

| Name the first revision | Keep both versions |
| --- | --- |
| [![Save as in Drawings](../examples/draw-first-save.png)](../examples/draw-first-save.png) | [![Changed on disk with Save as and Cancel](../examples/draw-file-changed.png)](../examples/draw-file-changed.png) |

## Text shortcuts

| Keys | Result |
| --- | --- |
| Ctrl+G then E | Open a blank editor |
| Ctrl+N, Ctrl+O | New tab or trusted file chooser |
| Ctrl+S, Ctrl+Shift+S | Save or save under a new name |
| Ctrl+A, Ctrl+C, Ctrl+X, Ctrl+V | Select all, copy, cut or paste |
| Ctrl+Z, Ctrl+Y or Ctrl+Shift+Z | Undo or redo in this tab |
| Ctrl+D, Ctrl+W | Close tab or window. Unsaved changes require a decision. |
| Ctrl+Shift+H, Ctrl+Shift+I | Toggle high contrast or cycle the interface size |

Text holds up to four tabs with sixteen undo steps each. A star marks edits since the last successful save. Save as takes a snapshot before opening the chooser. You can return to the text while the chooser is open. Later edits keep their star. A conflicting change on disk leaves both versions available, one in memory and one on disk. Use a new name to keep both on disk.

[TextFile](text.slurb) validates UTF-8 and accepts tabs and line breaks. It rejects binary controls, invalid sequences and files over 64 KiB. It retains the optional UTF-8 signature and the sequence of LF, CRLF and CR separators by line number. Extra lines use the first separator, or LF for new files. A missing glyph in Slurb's [original font](../text.md) does not change the stored text.

## Use Terminal

Press Ctrl+G then T in Apps. The current prototype continues the signed-in console session. Open Terminal again to bring it forward. A second user starts with a separate home and a fresh shell. The following example starts at the console.

```text
mkdir docs
cd docs
let mut n = 6;
desktop
```

Open Terminal. Run `pwd`, `n *= 7;` and then `n`. The answers are `/docs` and `42`. Use Up and Down to recall history. Returning to the latest entry restores a partially typed command. Ctrl+Shift+C copies selected output. Ctrl+Shift+V pastes a single line into the command field. Press Enter or Run to execute it. Ctrl+C interrupts a running command or an unfinished multiline statement. Close the desktop and evaluate `n` again at the console.

[![The shell evaluates n, refuses a file outside Ana's home and cancels an incomplete statement](../examples/terminal-alive.png)](../examples/terminal-alive.png)

The [shell](../../programs/shell.slurb) and [compiler](../../kernel/core/tools.slurb) run in their own processes. [Tty](../../kernel/core/tty.slurb) feeds one line at a time and parks the shell between lines of a longer statement. The command field accepts the shell's 127 ASCII characters. The transcript displays UTF-8. A response has a 60 KiB capture limit and the display keeps a bounded recent history. This is a Slurb shell terminal. Use the boot console for account administration, general program launch and machine diagnostics. The desktop currently has one shell session and supplies no POSIX pseudo-terminal or ANSI escape parser.

## Edit in the console or Terminal

Use `edit NAME` to open a UTF-8 file and `view NAME` to inspect one without changing it. A new name creates a buffer and first save creates the file. Both commands work in the UEFI guest before the desktop is running. The console editor owns the display directly. The same editor also runs inside Terminal, using its allocated surface.

| Action | Keys in Normal mode |
| --- | --- |
| Move | Arrows or h j k l, w b e, 0 ^ $, gg and G. A count can precede a motion. |
| Insert | i, a, I, A, o or O. Esc finishes an insertion. |
| Select | v selects characters and Shift+V selects lines. Esc cancels. |
| Delete or change | x, d or c with a motion, dd, cc, D or C |
| Copy and paste | y with a motion, yy, p or P |
| Repeat, undo and redo | . repeats a change. u undoes it. Ctrl+R redoes it. |
| Find | /text or ?text, then Enter. n repeats and N reverses direction. |
| Substitute literal text | `:s/red/blue/` in one line or `:%s/red/blue/g` throughout the document |
| Save | `:w`, `:wq` or `:w NAME` for a new name |
| Close | `:q` checks for unsaved changes. `:q!` discards one buffer and `:qa!` discards all. |
| Open another document | `:e NAME`, `:view NAME`, `:split NAME` |
| Manage up to four buffers | `:bn`, `:bp`, `:b 2`, `:split` and `:only` |

The [editor](commands.slurb) uses editable clusters and retains up to 32 undo entries per buffer. The display marks the active line, position, mode, dirty state and read-only status. Its Slurb highlighting recognizes common keywords, numbers, double-quoted strings and single-line comments. Syntax colors are hints. The compiler checks the program.

| Same edit inside Terminal | Text refuses to overwrite that edit |
| --- | --- |
| [![Terminal editing gui with Text still open](../examples/modal-0-guest-edited.png)](../examples/modal-0-guest-edited.png) | [![Text reports that the file changed elsewhere](../examples/modal-0-conflict.png)](../examples/modal-0-conflict.png) |

The [comparison test](../../kernel/tests/boot/ui/modal.slurb) starts each editor with `red red`. It inserts `let `, finds `red`, changes the first word to `blue`, repeats the change, undoes it and saves. Both files must contain `let blue red`. Text has the earlier version open during the Terminal edit. It offers Save as and the test reads the separate copy after reboot.

## Recover unsaved text

After a first Save, leave the editor open and type another change. Look for **Draft kept** and the colored mark by the status line in Text or the file name in the modal editor. The star still means the document has unsaved changes. Each editor tries to keep a private copy after half a second without input or after roughly three seconds of continuous input. A full disk, a busy system, an encoding error or lost access can leave the last copy out of date.

Open the same file for editing after an unexpected stop to preview a draft. A read-only view leaves it alone. Console, Terminal and Text share this feature.

* **Restore** or Y brings the draft into the editor. Undo returns to the text read from disk. Review before saving. If the original changed, use **Save as** or `:w NAME` to keep both versions.
* **Later** or Esc opens the saved file and keeps the draft for another time. Later has initial focus.
* **Discard** or Ctrl+D removes this draft. A normal save or an explicit request to discard edits also retires the current editor's draft. An independently open copy of the document has its own draft.

[![Text previews a draft after an external change](../examples/recovery-preview.png)](../examples/recovery-preview.png)

Run `drafts` at the console or in Terminal to find outstanding copies, including those whose original has been removed. The first column is the record name. For example, if the first column is `/.r1`, use `copydraft /.r1 rescued` to copy its bytes into a new document. Inspect the result before using `discarddraft /.r1`. Close the editor holding that draft first. A new file at the old path cannot claim an earlier document's draft.

[The supervisor](../../kernel/core/recovery.slurb) checks the account, document identity and writable file grant. Each record uses a volume entry, a 24-byte header and up to 64 KiB of UTF-8 content. Document edits after the last successful checkpoint can still be lost. Unsaved new documents have no file identity yet. A memory-only volume disappears on reboot. The development console is trusted, account isolation requires signing in and volume data is unencrypted.

## Recover a stalled app

Press Ctrl+G then A for **Tasks**, even with four clients open. Check the activity, CPU ticks and resident KiB. Use Up or Down and press Enter to request an ordinary close. An editor with unsaved changes may be waiting for your decision. Press Esc and check the editor before considering a forced stop.

After about three seconds without a reply, press Enter again to read the warning. Esc cancels it. **F** or the confirmation button stops that application. Changes since the last save or recovery copy can be lost. The selection follows a launch serial so a new process cannot inherit a confirmation. A running worker returns to the scheduler before cleanup. The compositor removes closed windows and keeps the remaining clients running.

[![Tasks warning in a separate test image with an unresponsive Coffee substitute](../examples/tasks-warning.png)](../examples/tasks-warning.png)

The [recovery test](../../kernel/tests/boot/ui/recovery.slurb) replaces Coffee in a separate VM fixture with a program that deliberately ignores Close. The regular image contains the real Coffee app.

## How the pieces fit

* [Editor](editor.slurb) and [Browser](browser.slurb) own panels, controls and callbacks. [Page](page.slurb) retains each tab's document, selection and edit history. The [guest adapter](../guest/desk.slurb) supplies the event loop and performs I/O.
* The [broker](../../kernel/core/broker.slurb) gives the built-in utilities distinct, nontransferable roles. Text cannot enumerate the home folder. Files and pickers return an exact object with the selected rights. The compositor verifies the destination channel for a drop. A single-use token ties the release to that destination.
* The user and desktop job own a bounded 64 KiB clipboard. Only participating roles can copy or paste. Closing a tab drops its grant. Revocation stops new operations and cannot take back data already delivered. An accepted I/O request can finish.
* The desktop can have four simultaneous display clients. Draw's private file worker uses no display slot. A picker needs a free slot. Tasks belongs to the compositor and remains available when all slots are in use. Files currently creates and opens documents and folders. Use shell commands for rename, copy and removal. Save as reserves a new empty file before publishing data. Draw attempts to remove an unused reservation when the editor closes the grant. It leaves the file alone if it changed, the controller is busy or the grant was revoked. After an interruption an empty file can remain.

See the [test recipes](../../kernel/tests/README.md#hypervisor-sessions) for the sign-in, document and recovery checks.
