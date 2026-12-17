# Desktop programs in a SlurbOS guest

Run `python build.py` on Windows or `python3 build.py` on Linux. Boot the resulting [UEFI image](../../README.md#run-slurbos). Enter `studio`, `coffee` or `viewer` for a movable window, `workspace studio` for two independent apps side by side, `workspace preview` to paint the cube, or `run snapshot` for a form that runs entirely off screen. The [run guide](../README.md#slurbos) explains the controls, optional file grants and limitations. These four class-based programs use the guest loader. The hosted kernel also has the small freestanding clients in `windows`, `workspace` and `draw`.

## Build and startup

[link.py](link.py) takes the same Graphics, Gui and app modules that run on the native hosts. For interactive programs it selects [the SlurbOS port](port.slurb) in place of Win64 or X11. The compiler checks interfaces, module order and the synchronous `slurbos-app-x64` profile. The linker derives the signatures of used `User` calls from [the guest stubs](../../kernel/platform/x86_64/user.asm), generates reference-call adapters and checks imports before building an image.

NASM produces ELF64 objects on both build hosts. GNU ld uses the [application script](program.ld) and the available host linker format. Only the text and initial writable bytes enter the SLX payload. For these built-in apps the loader receives a single static program with no DLL or shared-object dependencies. Payloads must fit the large-image layout, above 65,536 and at most 4,194,272 bytes. The shell compiler for small freestanding programs is a separate path. It cannot rebuild these applications in the guest.

For a separately distributed application see [Palette and the system toolkit](../installation.md#use-the-system-toolkit-or-ship-a-private-copy). [modules.asm](modules.asm) initializes the resolved graph and registers each module’s trace table.

[entry.asm](entry.asm) reserves the initial data and zero-initialized state at process offset `0x40000` with `Grow`. The code starts at `0x807fc00000`. Startup copies the writable prefix, sets up an empty argument list and enters the synchronous runtime. The private adapter maps runtime requests to the guest's anonymous memory, thread identity, yield, console and exit services. Large pooled buffers can decommit and recommit pages. Each program runs on one thread. Native path operations, a general-purpose dynamic loader and arbitrary runtime services are outside this port.

## A form without a window

The [snapshot entry point](snapshot.slurb) links [the same form](../examples/greeting.slurb) as the interactive example. Its build omits the display adapter and window protocol. `run snapshot` starts an ordinary shell job. It fills the name field, sends Enter through the GUI, renders a 360 × 100 image, encodes it and prints the resulting byte count and checksum. On a fresh boot, `screen` reports `no frame shown` before and after the job.

To save the PNG as well, use `touch card` and then `runrw snapshot card`. The caller grants read and write access to one empty file at handle 2. A second run with the same file refuses to overwrite it. [CommitBytes](commit.slurb) uses the same version-checked publication as Draw.

## Processes and file handles

[Jobs.Windows](../../kernel/core/jobs.slurb) starts the compositor and a foreground app with an allowance of up to 24,576 pages. The [split workspace](../presentation.md#a-slurbos-workspace) launches Draw alongside a separate viewer with its own allowance of up to 16,384 pages. Both allowances are also capped at two thirds of physical memory. Each client can present one surface in that workspace. Only Draw receives the requested files. The viewer renders its own texture unless the user explicitly launches live preview.

`desktop` starts the compositor, which opens the [keyboard picker](../text.md#choose-a-keyboard-in-slurbos) on an unconfigured system. [OpenApp](../../kernel/core/jobs.slurb) checks its private session right, screen ownership and introduction port, then starts the requested built-in app. Clients receive a send endpoint and any required console output. [Files, Text and Draw](../desk/README.md) also receive a nontransferable role at handle zero. The [broker](../../kernel/core/broker.slurb) binds the role to this job and user. Request 60 exchanges selections and clipboard text through the caller's message page or a checked staging buffer. The compositor can request sign-in actions and inspect or stop its own clients. Only the preview command establishes a live image channel. The desktop accepts new clients after every window closes. It allows up to 8,192 pages for the compositor and limits live clients to four.

The [picker](keyboard.slurb) gets one extra send-only handle. It can report a two-byte choice once. The job supplies the saved selection at launch and publishes a validated change after a clean desktop exit. The saved file cannot be read or written directly by the picker. Ctrl+Space only changes the current layout.

Coffee and its counter use the same [presenter and window classes](../application/application.slurb) as on Windows and Linux. Their [startup](../apps/coffee.slurb) attaches a custom background and a text handler, then gives both presentations to the dispatcher. Draw and the viewer handle events directly.

The [window adapter](port.slurb) uses the common [protocol](../graphics.md#protocol-1-in-slurbos) and the existing shared buffer client. It copies damaged RGB pixels from the application image respecting both strides and submits precise rectangles on 1.1 through 1.3 or full rows on 1.0. The compositor keeps a private snapshot. Application code holds references to its windows and controls. Version 1.3 also supports [local captions and keyboard review](../reader/README.md). See [Settings](../desk/README.md#adjust-the-desktop) for live scaling, high contrast and the magnifier.

| Handle in the application | Purpose |
| --- | --- |
| 0 | Nontransferable role for a desktop-launched utility, the Draw editor or its writer |
| 1 | Console output for the foreground program |
| 2 | Optional existing document granted to `studio` |
| 3 | Introduction port for the window service |
| 4 | Optional existing empty PNG export destination granted to `studio` |
| 5 | Optional existing empty Save As destination granted to `studio` |
| 6 | Only in `workspace preview`, an image channel from Draw to the viewer |
| 7 | Only in `workspace preview`, an acknowledgement channel from the viewer to Draw |
| 8 | Draw submits write requests to its private writer process |
| 9 | Draw receives a completion ticket and result from that writer |
| 15 | Nontransferable [private data](../lifecycle.md#data-contract) for the installed app |

Draw opened through **Apps** or **Files** uses [the trusted chooser](selection.slurb). It starts without fixed file handles. The chooser checks the listed revision and hands over an object, its revision, its leaf name and the selected rights. Draw rejects a changed object before installing it. Ctrl+O opens a separate instance. Save on a new page, a PNG import, a read-only selection or a layered PPM requests a fresh name. The editor seals the revision **before** asking for the destination. Ctrl+K lets you keep drawing with the chooser open. Only a successful Save or Save As switches documents. PNG export keeps the working file and the dirty marker.

`studio PAGE EXPORT COPY` checks that the grants are distinct. Omit `COPY`, both destinations or all three arguments to reduce access. Neither the compositor nor the other apps receive the drawing grants. [Guest storage](storage.slurb) reads a revision and checks it again after decoding. Publishing copies the complete encoded file into an aligned allocation and calls `ReplaceFile` with its expected version. The kernel publishes it in one transaction or refuses it. Each file has its own revision. A stale save leaves the document dirty and offers Save As when handle 5 is available. Only a successful switch changes the active document to handle 5. Later saves use its new revision. PNG export keeps using handle 4. A scratch window cannot acquire a document by guessing a path.

For a desktop drawing or a writable console launch, the launcher starts [a second instance](writer.slurb) of the built-in Draw image as a file worker. In a desktop launch it also has a role bound to its one editor. The editor [packs](mail.slurb) one or two read-only blocks, then sends a revision number and edit ticket. For a console launch it sends a write-only handle. For a chooser grant the [broker](../../kernel/core/broker.slurb) derives one write-only handle for that worker and checks the grant again at use. Only a complete request can publish. The worker checks the block extents, decodes the snapshot, encodes the final file and closes the delegated handle. The editor polls for completion alongside input and preview messages. The file is clean only at the saved revision.

[Approved launch](../permissions.md#try-the-current-implementation) can start an installed copy of the same image with a read or edit ticket. Read-only launch omits the writer. Both direct and approved launches of installed Draw use handle 15 for the user's interface scale. It survives a same-object move. Built-in scratch drawings, the writer and the compositor have no access to those private preferences.

## Live preview

In `workspace preview [PAGE [EXPORT [COPY]]]`, [Draw](studio.slurb) sends a copy of the initial page to the [viewer](viewer.slurb). A finished stroke, layer edit, Undo or Redo changes the revision. A held stroke, pan, zoom, selection of a brush, Save and PNG export leave it alone. Updates include unsaved work. The viewer sees the visible layers over white paper. Hidden pixels and layer names stay private. The viewer can retain pixels it has received. Use `workspace studio` to avoid sharing.

[LinkPreview](../../kernel/core/jobs.slurb) grants two one-way channels before either program opens a display. [The transfer code](preview.slurb) detects the grants at startup while these slots are still reserved for the launcher. Only the programs at the two ends participate. The compositor still receives ordinary screen surfaces.

* One message carries a read-only shared memory handle and five bytes. The first byte is version 1, then the width and height as two little-endian 16-bit integers. The image is an array of opaque ARGB words with no row padding. Neither document metadata nor the editor's private memory is shared.
* Draw packs the page, unmaps it and closes its writable handle before transferring the read-only handle. The viewer checks the version, dimensions, maximum of 349,525 pixels and the mapped page count. It copies the pixels into a private image, unmaps the source, closes the handle and acknowledges with an empty message.
* At most one picture is in transit. If the viewer is slow, Draw continues accepting edits. Once the acknowledgement arrives, Draw offers the current revision if it changed. This may skip intermediate states. An acknowledgement reports that the picture was consumed. Display timing is separate.
* `User.Wait(-1)` wakes on either the application channel or the window service. `Desktop.Next()` consumes one adapter event and returns control even when the app should ignore that event. `Desktop.Wait()` remains a convenience for apps interested only in window events.
* Closing the viewer leaves the editor usable. Closing the editor leaves the last received texture available for rotation. An invalid transfer or unavailable buffer ends the link. Each side can continue working independently.

## Reproducible checks

Use `python kernel/tests/boot.py vmware --picker --disk` to [exercise the desktop chooser](../../kernel/tests/picker.py) across two boots. The host checks the actual sector chains and image data of both conflicting documents, the exported PNG and the new drawing made by editing the PNG.

Use `python kernel/tests/boot.py vmware --studio` and `python kernel/tests/boot.py vmware --clients` with the [VMware test setup](../../kernel/tests/README.md). The first test rejects invalid grants, draws through the guest input path, exercises undo and redo and compares two PNG exports made before and after reopening. It cancels and accepts Save As, checks the updated title and unsaved marker, edits and reopens the copy, then verifies that the original file is intact. The second checks the off-screen receipt and file bytes, refuses an occupied output, then drives Coffee and the 3D viewer. Use `--workspace` to exercise both panes, focus, expansion, resizing and a save and export while the viewer is running. Use `--preview` for unsaved updates, rotation, undo, redo and both close orders. Use `--enlargement` for a 200% desktop with [Draw and the viewer together](../examples/scale-added.png). The tests check page recovery and compare client pixels against the same [reference frames](../../kernel/tests/clients.py) used by `python desktop/tests.py preview`. The comparison excludes the small resize grip drawn by the compositor.
