# Update, import and remove SlurbOS applications

Drawings and other documents opened through the picker or shell live wherever you put them. This guide covers the application's own settings and saves. Those follow a particular user, installation and release.

## Try it with Notebook

In a fresh [SlurbOS guest](../README.md#run-slurbos), run these commands.

```text
install legacy book
install modern new
run book
appdata book
releases book
replaceapp book new
run book
importprevious book
run book
releases book
```

The [old](../programs/offline/legacy.slurb) and [new](../programs/offline/modern.slurb) versions have the same module and function names. The old one writes the two letters `OK`. The new one expects the number of letters before the text. On its first launch it reports `new notebook defaults`. After import the first run makes an edit in the new format. Its next run reports `reopened edited notebook`.

Use the earlier number from `releases book` with `rollbackapp book 1` on this fresh disk. Run `book` again with `run book`. It opens the original two letters. Restore the newer release using the same command with its number to see the edited version again. Release numbers are local to each installation and can skip values after moves and restorations.

A [failed](../programs/offline/reject.slurb) or [stalled](../programs/offline/timeout.slurb) importer writes to a temporary copy. The old record and the active one remain intact. The launcher limits CPU use, elapsed time and dispatch count. The importer receives no console, document, folder, network or launch handles. It can read the source's settings and saves and replace the destination's settings and saves. A successful exit must include at least one write. The launcher checks the loaded providers and destination version again, then publishes the whole record in one transaction.

## Commands

| Command | Effect |
| --- | --- |
| `appdata`, `appdata APP` | Show this user's records and byte counts. The second form labels the active record and earlier records for that installation. |
| `releases APP` | List active and archived entry numbers. |
| `replaceapp APP NEW` | Save the old executable and activate the checked replacement. The replacement opens its own data. |
| `replacekeep APP NEW` | Carry the operator's live approvals forward to a validated replacement. Other users must approve it separately. |
| `rollbackapp APP NUMBER` | Validate and activate a saved entry. This clears file grants and leaves per-release data intact. |
| `importprevious APP` | Use the sole inactive record for this app. If the choice is ambiguous, inspect `appdata APP` first. |
| `importdata APP RECORD` | Run the destination's `int Import()` with a copy of a selected personal record or portable State file. |
| `clearcache APP` | Clear the active release's cache. |
| `forgetdata RECORD` | Permanently remove the selected personal record from the live filesystem. This includes its saves and local-only data. |
| `removeapp APP` | Remove the named executable or recognized app directory, pins, grants and archived entries. Personal records remain available through `appdata`. |

A normal [copy](installation.md#programs-folders-and-discovery) gets a new identity and defaults. A same-object rename keeps the existing data key. A new file at the old path cannot use the former object's records by name. The same user can choose a record explicitly after reinstalling. Treat a record path as a way to select data, never as proof of ownership. Even the operator's import and deletion commands check the owner.

## Make a portable copy

**Anyone with access to this folder can read the exported settings and saves.** Use a new destination. From the original demonstration, with either version of the notebook active, try the following.

```text
portable book Pocket
runportable Pocket
ls Pocket/Data
```

The [exporter](../kernel/core/portable.slurb) copies the executable and recognized resources into `Pocket/Program`. It prints the path of a file under `Pocket/Data/<number>/State`. `runportable` directs settings and saves to that file. Cache and local-only writes last only for the process. The original installation stays separate. Ordinary `run Pocket/Program` uses this installation's regular local defaults and private record. An explicit `importdata` can pass a portable State file to a compatible importer.

`removeportable Pocket` removes the code and the data inside that copy. The removal commands refuse unrelated files at the app root, unexpected portable data, protected folders and a working directory or ancestor. Keep documents outside app-owned folders such as `Resources`, `Libraries` and `Plugins`. Removing an entry from the live filesystem does not securely erase old sectors.

## Data contract

* [Private storage](../kernel/core/settings.slurb) keeps one `SAP1` record per user, entry identity, entry release and ordered set of installed provider identities and releases. Compatible system toolkit updates keep the same key. Data is under the user's `AppData` directory. Paths are short enough for the older guest filesystem. Active and earlier records are separate. Ordinary file handles cannot read or overwrite them.
* Installed apps use handle 15 with `User.ReadPrivate(handle, part)` and `User.WritePrivate(handle, part, count)`. Part 0 holds settings up to 512 bytes. Parts 1, 2 and 3 hold saves, cache and local-only data up to 4092 bytes each. Reads return the byte count and put the current record version in scratch bytes 0–3, followed by the payload. A write checks that version and returns the next version. A stale version returns −8. The storage queue can return −6 while busy. Read again before a new edit. The settings-only calls use the same record.
* During `Import`, parts 4 and 5 contain the selected settings and saves. Read the destination part to get its own current version before each write. Cache and local-only data are unavailable to the importer. Apps without a compatible import entry cannot perform migrations.
* A portable file starts with `SPT1`, followed by three little-endian 32-bit integers giving total bytes, settings length and save length. Only the two declared payloads follow. It contains no OS-issued login codes, permissions, user IDs or cache. The OS cannot recognize secrets an application itself puts into a shareable field. Part 3 excludes bytes from export but provides no encryption or secure credential vault.
* [Entry activation](../kernel/core/releases.slurb) writes the release stamp and executable bytes as one checksummed file generation. The archive contains the original unlinked entry. Restoring an entry checks its dependencies again. If a library was independently overwritten, restore a compatible library separately. There is no multi-file power-loss transaction. An interrupted directory transfer or removal can leave a partial tree.
* Accounts and approvals on a disk [survive a restart](permissions.md#saved-accounts-and-approvals). The development console's approvals end with the boot. A new secondary account cannot take over an old home just by reusing a name. Removing an account also removes its private application data. The [account limits](permissions.md#limits-and-guarantees-of-this-build) still apply. Back up documents separately.

## Verification

The [kernel checks](../kernel/tests/permissions.slurb) exercise interruption at four publication boundaries, stale versions, private sections and sanitized export. The hosted tests check the command transcripts using immutable program twins. Only the guest runs new executable code from disk.

```sh
slurb run . --check offline_applications
slurb run kernel/tests/boot vmware --lifecycle --disk
```

The [two-boot test](../kernel/tests/boot/lifecycle.slurb) creates a fresh scratch disk. It checks failed, interrupted and successful imports, rollback and a later edit, the loss of the development console's grants across a reboot, portable files, separate accounts, removal and explicit import after uninstall.
