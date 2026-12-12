# SlurbOS application permissions

The permission model assumes isolated processes, planned for [K08](../kernel/roadmap.md#after-the-mvp). The MVP shell and its linked Hello module share one trusted address space. The [desktop roadmap](roadmap.md) describes how to test isolation once the kernel can enforce it.

## Decisions

- Logging in gives the user control over the desktop. Launching a program gives it only the resources needed to start and the rights explicitly granted to it. This also applies when the user can administer the machine.
- Keep persistent grants on the local filesystem, associated with a protected application installation and scoped to a user. An installation may be a single executable or a directory with designated entry points. Names, paths, package metadata and version labels confer no authority.
- A user can grant an application access to a particular file or directory. The kernel enforces the scope of access. Desktop software chooses where to store settings, how to present a picker and how to explain or revoke a grant.
- A deliberate manual update of the same installation can retain its grants. Copying the program to a different machine carries no permission to use that machine's resources. Copying files back over a familiar path cannot restore a deleted installation's grants.
- No developer signature, trust in a publisher or automatic update mechanism is part of the kernel contract. The local user decides whether to replace protected code. Binary compatibility checks do not establish permission to execute.

## Example session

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

At launch, resolve the actual entry and the [complete import graph](design.md#loading-libraries). Bind validation and execution to the same open objects. Check local grants before supplying handles. A loader must reject a provider that changes between validation and mapping. Writable settings, documents and caches must never become implicit code search locations. Apply the same rule to plug-ins, startup scripts and helper binaries that would exercise the grant. An unexpected change suspends reuse of the grants pending user review.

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

**Proposed verification scheme.** Authenticate each permission record with a secret stored on the local machine and kept off removable media. Include the user, installation, code revision, target, rights and generation in the authenticated data. Verify the actual protected files again when media may have been modified offline. Never trust a key supplied by the same disk as the grant.

An authentic old record can still be replayed. An exact disk clone can carry the same volume identity and metadata. Supporting persistent trust across detach, restore and cloning requires local information that cannot be rolled back with that disk. Until that exists, prefer session grants for untrusted media. A filesystem that cannot preserve the required protection can still store applications and personal files.

### User interaction

Prefer a single user action that also conveys intent. Opening, dragging or saving a document can supply a scoped handle. Paste transfers the selected content. Background clipboard reading, screen capture, microphone, camera, network access, arbitrary cross-application control and automatic startup require separate authority. A denied request should explain the missing operation and give the user a direct way to change it. Avoid repeated prompts in a loop.

Offer a per-application view of persistent rights, current resource use, active sessions and a reset action. Users should be able to grant and revoke access to a folder without writing a rule. A development environment can ask for a project directory and delegate a smaller set of rights to a compiler or test process. Running untrusted build output with the editor's full permissions would defeat that boundary.

### Unresolved policy

- **Revocation.** Prevent new opens and delegation immediately. Define what happens to outstanding I/O, mappings and live handles before promising immediate cutoff. If stopping an instance is necessary, tell the user. Revocation cannot destroy copies of data already read.
- **Shell.** Define how users grant access through command lines, including paths, pipelines, scripts and programs launched by other programs. The MVP shell cannot run host commands or access host files.
- **Shared installations.** An update approved by one user must not silently expand another user's trust. Decide when other users must review changed code before their previous grants become active.
- **Recovery.** Specify the behavior of local keys, revocations and installation identity during backup, transfer and machine recovery. Copying a portable folder must work without exporting credentials or access records.
