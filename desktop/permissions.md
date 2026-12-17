# SlurbOS application permissions

SlurbOS can run an installed program with access to one selected file. Choose the installation and file in [Permissions](desk/README.md#give-an-installed-application-access) or at the trusted shell. [The launcher](../kernel/core/jobs.slurb) starts the verified image with restricted handles. UEFI runs it in user mode. The hosted kernel exercises the same decisions inside one development process.

## Decisions

- Logging in gives the user control over the desktop. Launching a program gives it only the resources needed to start and the rights explicitly granted to it. This also applies when the user can administer the machine.
- Keep persistent grants on the local filesystem, associated with a protected application installation and scoped to a user. An installation may be a single executable or a directory with designated entry points. Names, paths, package metadata and version labels confer no authority.
- A user can grant an application access to a particular file or directory. The kernel enforces the scope of access. Desktop software chooses where to store settings, how to present a picker and how to explain or revoke a grant.
- A deliberate manual update of the same installation can retain its grants. Copying the program to a different machine carries no permission to use that machine's resources. Copying files back over a familiar path cannot restore a deleted installation's grants.
- No developer signature, trust in a publisher or automatic update mechanism is part of the kernel contract. The local user decides whether to replace protected code. Binary compatibility checks do not establish permission to execute.

## Try the current implementation

Start with a fresh UEFI test image. The development console has full operator access. To try user switching, enter the following commands. Use throwaway codes of 4 to 64 printable ASCII characters at the separate prompts. Never use a real password. Keep this experiment on a disposable volume. On a disk these accounts are [saved](#saved-accounts-and-approvals) and the next boot starts locked.

```text
install studio
mkdir Apps
mv studio Apps
setowner op
adduser ana
adduser bia
lock
login ana
mkdir art
touch art/page
allow edit /Apps/studio art
permissions
launch edit /Apps/studio art/page
```

Draw, press Ctrl+S, enlarge the interface with Ctrl+Shift+I and close with Ctrl+W. Reopen with the same launch command. To change accounts, enter `lock` then `login bia`. Bia starts with an independent home, no permission to Ana's drawing and default settings for the same program. Use `users` and `whoami` to inspect the session. `login op` at the locked prompt returns to the operator after the code check.

| Command | Effect |
| --- | --- |
| `allow read APP ITEM` or `allow edit APP ITEM` | Approve reading or reading and writing a file or the files below a directory. Replacing the same approval retires its old ticket. |
| `launch read APP FILE` or `launch edit APP FILE` | Supply just one ordinary file at handle 2. Read-only Draw can open the page but cannot save to it. |
| `permissions` | List this user's applications, targets, rights and status. `[saved]` survives a restart, `[session]` ends with this boot and `[stale]` needs a new decision. |
| `revoke APP ITEM`, `revoke APP` or `revoke all` | Retire a particular approval, all approvals for one installation or all current user's approvals, including stale entries. |
| `replaceapp APP NEW` or `replacekeep APP NEW` | As operator, validate a second installed executable and publish it over the first. The first form clears the operator's grants. The second requires live approvals and issues new tickets for them. Other users must approve the changed release again. |
| `lock` or `logout` | Both return to a locked prompt. Lock keeps running access for the next login. Logout ends it and the next login issues fresh tickets for the saved approvals. Neither removes an approval or private settings. |
| `passwd` or `passwd NAME` | Change your own code, or any code as operator. Both ask for the current code of the signed-in user. |
| `rmuser NAME` | As operator, remove an account with its approvals and private application data. Its documents stay under `/Users/NAME`. |

On a host without a guest display, use `install reader`, `write page hello`, `allow read reader page` and `launch read reader page` from the development console. The [hosted checks](../kernel/tests/hosted.py) include `python build.py --check application_sessions` on a built host. The [VMware check](../kernel/tests/boot.py) uses `python kernel/tests/boot.py vmware --permissions`.

### Saved accounts and approvals

`setowner` saves the account table on an attached disk. From then on every boot of that disk starts locked, at the console and on the desktop. On a RAM disk everything ends with the boot.

- **Codes.** The table holds a random 16-byte salt and a PBKDF2-HMAC-SHA256 result with 600,000 rounds for each account, never the code. One sign-in takes roughly half a second. A lost code can be replaced by the operator. A lost operator code cannot be recovered.
- **This machine.** The loader keeps a random 32-byte secret in UEFI firmware storage, in the variable `SlurbOSMachine`. It creates the variable on the first boot of any machine with RDRAND. Only code that runs before the firmware hands over control can read it. Both records carry an HMAC under that secret.
- **Approvals.** A saved approval names the user's home, the installation and its revision, the target, the rights and the SHA-256 of the complete program image with its libraries. It is checked against the disk at sign-in and only then becomes a live ticket. A changed program, a recreated file or a different system toolkit needs a new decision. File choices made in a picker are never saved.
- **Another machine.** If the seal does not match, the disk was moved, its records were edited or the firmware storage was reset. Only the operator can sign in. The other accounts stay but need a new code from `passwd NAME`, and all approvals are dropped. An unreadable table admits nobody.
- **No secret.** Without RDRAND or writable firmware storage, new accounts last for the boot.
- **Recovery console.** A [startup failure](../IMPLEMENTATION.md#starting-from-a-disk) opens a console that anyone at the machine can use. It shows no file names or contents. It refuses a repair that could remove the account table.

The disk is not encrypted. Anyone who can write it from another system can read every file, delete the account record and return the volume to the development console, or put back an older pair of records from the same machine. The [hashing](../kernel/core/seals.slurb) was written for this project from the published standards and has had no outside review.

### Limits and guarantees of this build

* The operator is trusted and can inspect every home. [Accounts](../kernel/core/accounts.slurb) allow one operator and up to 15 other users. A new account requires a new home under `/Users`. A directory left by a removed account is never automatically adopted. Secondary users see their own home as `/` and can refer to a shared executable under `/Apps/` when granting or launching. The ordinary shell is still a development environment.
* The shell reads codes without echo or command history. There is no secure boot. Locking the prompt does not hide existing console output or protect physical media.
* [Approval](../kernel/core/access.slurb) binds a local user, an installation's object identity and revision, its exact executable bytes, the selected object and the allowed operations. The launcher compares the same staged image it hands to the loader. A boot image matches only after a full byte comparison. Other installations retain a supervisor copy. Copying, deleting and recreating or reinstalling code cannot revive a ticket.
* A folder grant authorizes selection of a file below that folder. It gives the program no path lookup, listing, create or delete operation. Each handle lookup checks object identity and current folder membership. Delegation can reduce rights and keeps the original ticket. Revocable handles cannot map file pages. The filesystem has no symbolic links, nested mounts or cross-volume move.
* A revoked ticket fails new lookups and transfers. Requests already accepted by the kernel queue can finish. No operation can take back bytes already read. The foreground shell waits for the job to end. Live revocation is checked at the [kernel boundary](../kernel/tests/permissions.slurb).
* [Private data](lifecycle.md#data-contract) lives in versioned records on the selected volume. Installed programs can use handle 15 for their own record. A write requires the current version. Draw stores its interface size in the settings section. Moving the same installation keeps it. Updating the code starts with separate data.
* Up to 128 approvals can be live or saved, over all users. Ticket numbers are never recycled within one boot. Remounting ends every live ticket. A copy of the disk on another machine carries no usable approval. Recovery, rollback protection and detachable volumes remain from the design below.

### File choices in the guest

Press Ctrl+G then F to open [Files](desk/README.md#work-with-files) or Ctrl+O in Text. The picker grants access to one document until its tab closes. **Read only** prevents editing. **Save as** requires a fresh name and switches the tab to that new file after successful publication. Ctrl+G then P opens Permissions. Select an entry, check its resource and duration, and choose Revoke. The same app can keep another tab open with its own independent grant.

In [Draw](desk/README.md#save-a-drawing) the permission belongs to one editor instance. **Read only** lets you sketch on a copy in memory. It cannot replace the selected file. Draw's private encoder receives write access for a submitted destination. It cannot use the other editor's grant, read the destination, list a folder, forward a handle or borrow it a second time without another request. A revision change during delivery invalidates the selection. Revocation also invalidates a pending delegation and further uses of an already borrowed handle.

The [broker](../kernel/core/broker.slurb) checks the utility's built-in image, role, session and user, the selected file identity and version, the submitting process and the chosen recipient. A stale selection, cross-user object or reused drop token fails. These roles only cover the supplied utilities. General installed software still uses explicit launch grants.

### Reviewing an installation

Use **Add access** in Permissions to review a [discovered application](installation.md#programs-folders-and-discovery) and a selected document or directory. A folder approval allows the launcher to pass any qualifying file below it, including a file added later. Each launch still receives just the chosen file. Separate file and folder approvals can overlap. Removing one leaves the other in force.

The browser reads candidate names from directory metadata. Only the trusted Permissions process can request a review. The [kernel](../kernel/core/access.slurb) retains the checked image and its dependencies, the two object identities and versions, the proposed rights and any ticket about to be replaced. A pending review grants no access. Confirmation uses the retained choice, checks the staged image again and refuses a changed installation, changed object or replaced approval. Closing, cancelling or logging out releases the proposal. If the file queue owns the staging area, wait for the active operation to finish and retry.

Names wrap across review pages. The last page enables the action and Cancel has initial focus. When an unsupported character, ambiguous trailing space or malformed input could obscure the name, the review shows escaped bytes. This version supports user-initiated approvals. Applications cannot force a permission dialog to open.

## Example of the planned graphical session

A user copies `DrawingApp` into an applications folder and starts it offline. The application can load its protected program files, open a window and use its private state. It cannot list the user's home directory. When the user selects `Pictures/drawing.png` in the system file picker, the application gains access to that file alone. The other files in `Pictures/` stay private.

The user then grants `DrawingApp` ongoing read and write access to `Art/`. The permissions panel lists the folder, the allowed operations and the duration of the grant. A second user running the same executable has separate state and grants. Installing another version in a different directory also creates a separate installation. Both versions can run side by side.

If the user explicitly replaces the original installation, the update screen lists the grants the new release would retain, including access to `Art/`. The user can clear those grants. The new release starts with fresh private settings unless the user imports a copy. Edits to documents in `Art/` remain visible to every release the user authorizes. See [configuration and personal files](design.md#configuration-and-personal-files).

## Proposed implementation

### Separate identity, stored grants and live access

| Record | Contents | Lifetime |
| --- | --- | --- |
| Installation | Local volume identity, filesystem object identity and generation, protected code revision, approved entries | Survives an ordinary rename of the same object. A fresh copy gets a new identity. |
| Persistent grant | Local user, installation, target object or service, permitted operations, scope, validity and revocation generation | Stored as protected filesystem metadata. Only a trusted user action or system policy may expand it. |
| Capability | Kernel handle for a particular open object and a bounded set of operations | Valid in the receiving process until closed, revoked or expired under its contract. |

Use the installation directory as the stable root for an application containing multiple files. Protect the association itself from writes by the application. Keep a designation of the allowed launch entries and code revision under that protection. For a single-file installation the desktop needs a controlled replace operation that transfers the association to the newly installed object. An ordinary delete followed by a create always makes a fresh object.

At launch, resolve the actual entry and the [complete import graph](design.md#loading-libraries). Bind validation and execution to the same open objects. Check local grants before supplying handles. A loader must reject a provider that changes between validation and mapping. Writable settings, documents and caches must never become implicit code search locations. Apply the same rule to plug-ins, startup scripts and helper binaries that would exercise the grant. An unexpected change suspends reuse of the grants pending user review. A [compatible system toolkit update](installation.md#use-the-system-toolkit-or-ship-a-private-copy) can retain existing grants after verification.

Check rights on operations against the resolved resource. For a folder, constrain further resolution to the selected tree. A link, mount or concurrent rename must not redirect an authorized operation outside it. Distinguish listing, reading, creating, modifying and deleting where the distinction matters. A write-only save destination need not expose a directory listing.

Threads in a process share its protection boundary. A new process receives an explicit set of handles, with rights no broader than the sender can delegate. An IPC service must act on the client's authorized resource for that request. Having permission to call a service cannot by itself grant access to every file the service can open.

### Filesystem operations and trust

| Operation | Expected behavior |
| --- | --- |
| Rename or move within one volume | Preserve the association when the actual object and its protection survive. Revalidate if the destination permits untrusted code changes. |
| Copy, including a copy-on-write clone | Create a separate installation even when all physical data blocks are shared. |
| Move across volumes | Treat as copy and removal. A new grant requires local authorization. |
| Delete and recreate at the same path | Invalidate the old association. Reuse of an object number must not revive it. |
| Change a file in the protected code set outside a manual update | Deny the write or suspend inherited access until the user approves the changed code. |
| Replace the program through the desktop | Stage the new code, validate it, show retained permissions and commit the user's choice atomically. Keep existing instances bound to their old code or close them first. |
| Insert a disk from another machine | Treat its bytes as data. Ignore foreign permission records, even when usernames and paths match. |
| Restore a backup or attach a cloned disk | Require proof of current local authority. If freshness or object identity is ambiguous, request a fresh local grant. |

**Verification scheme.** The current build seals its records as described [above](#saved-accounts-and-approvals). Authenticate each permission record with a secret stored on the local machine and kept off removable media. Include the user, installation, code revision, target, rights and generation in the authenticated data. Verify the actual protected files again when media may have been modified offline. Never trust a key supplied by the same disk as the grant.

An authentic old record can still be replayed. An exact disk clone can carry the same volume identity and metadata. Supporting persistent trust across detach, restore and cloning requires local information that cannot be rolled back with that disk. Until that exists, prefer session grants for untrusted media. A filesystem that cannot preserve the required protection can still store applications and personal files.

### User interaction

Prefer a single user action that also conveys intent. Opening, dragging or saving a document can supply a scoped handle. Paste transfers the selected content. Background clipboard reading, screen capture, microphone, camera, network access, arbitrary cross-application control and automatic startup require separate authority. A denied request should explain the missing operation and give the user a direct way to change it. Avoid repeated prompts in a loop.

Offer a per-application view of persistent rights, current resource use, active sessions and a reset action. Users should be able to grant and revoke access to a folder without writing a rule. A development environment can ask for a project directory and delegate a smaller set of rights to a compiler or test process. Running untrusted build output with the editor's full permissions would defeat that boundary.

### Unresolved policy

- **Revocation.** The session implementation blocks new use and permits accepted requests to finish. Decide how to explain outstanding work and handle future revocable mappings before exposing them.
- **Shell.** The trusted shell supports explicit grants. Define delegation for pipelines, scripts and child processes.
- **Shared installations.** Other users must approve a replaced release again. Define how the desktop tells them what changed.
- **Recovery.** Specify the behavior of local keys, revocations and installation identity during backup, transfer and machine recovery. Copying a portable folder must work without exporting credentials or access records.
