# SlurbOS desktop roadmap

**Current status.** D00a through D00e have working implementations. D01 supports protected launches with saved accounts and approvals. D02 runs self-contained application folders in the guest. D03 supports updates, isolated migration and rollback. D04 has a [usable guest session](desk/README.md) with a file manager, permissions, graphical editing and task recovery. D05 has [single-CPU and storage measurements](responsiveness.md) with replayable observations. Follow the [run guide](README.md) for the applications and tests. SlurbOS, Linux and Windows use the same class-based Draw, Coffee and viewer sources with separate adapters. See the [guest port](guest/README.md) for the static runtime and the smaller freestanding clients that still exercise protocol 1. Each remaining release criterion stays open until verified on its target.

| Step | Working implementation and evidence | Main gaps |
| --- | --- | --- |
| D00a | [Software 2D and programmable 3D](rendering.md#software-implementation) share images, clipping and checked submission. [Curves, transforms and gradients](rendering.md#paths-and-gradients) have a common reference image. [Flattened paths](rendering.md#reusing-path-geometry) and [image fills](rendering.md#drawing-an-image-inside-a-path) share the curve renderer. [Cached masks](rendering.md#reusing-an-icon) let Draw recolor icons without repeating the scan conversion. [Guest image](../programs/toolkit/image.slurb) and multi-page screen refusal tests exercise the display boundary. [Device selection](rendering.md#software-and-accelerated-providers), [full-detail frame scheduling](rendering.md#full-detail-interactive-frames) and [bounded GPU reuse](rendering.md#reusing-completed-frames) have [paired frame and input measurements](rendering.md#measuring-the-viewer). | Scan-out latency, GPU readback cost and SlurbOS hardware support |
| D00b | [Protocol 1.3](graphics.md#protocol-1-in-slurbos) supports four connections and eight windows within quotas. [Hosted sessions](../kernel/tests/models/windows.slurb) cover stalls, obsolete frames, generation reuse and client loss. Both host adapters and the [guest adapter](guest/port.slurb) open independent windows. The [session launcher](README.md#open-apps-in-one-session) starts built-in and installed apps with limited rights. [Frame traces](verification.md#hosted-desktop-frames) measure damage. [Independent window scales](graphics.md#scale-and-displays) run on Windows and X11. | Larger SlurbOS displays, physical multi-monitor transitions, native display latency and broader document integration |
| D00c | [Original scalable face](graphics/face.slurb), supported accent clusters, selection, composition state, scrolling, [word wrapping](text.md#wrapping-and-selection), [native input methods and caret positioning](text.md#native-input), a [30-layout SlurbOS picker](text.md#choose-a-keyboard-in-slurbos) and scale tests at 100%, 125% and 200% | Live third-party candidate tests, mixed-scale SlurbOS outputs, more character ranges, shaping and bidirectional runs |
| D00d | [Object controls](gui/controls.slurb), [embedded panel groups](presentation.md#sharing-one-image-inside-a-program), [prioritized constraint layouts](gui/constraints.slurb), direct handlers, commands, [radio groups](gui/radio.slurb), [sliders](toolkit.md#sliders), modal dialogs, keyboard menus, whole-interface enlargement and [Windows and Linux assistive services](toolkit.md#assistive-services). [Coffee and counter](apps/forms.slurb) run on all three targets. | Host screen reader walkthroughs, a broader control set and plug-in loading |
| D00e | [Slurb Draw](apps) covers pencil, line, eraser, pan, zoom, undo, redo, [editable pixel layers](README.md#paint-with-layers), [Slurb drawings and PNG import and export](drawing.md). [Host workers](apps/writer.slurb) handle Open, Save and Export. [A guest writer](guest/writer.slurb) handles Save, Copy and Export. The [host path picker](toolkit.md#choosing-a-file) works alongside typed paths. The [desktop picker](desk/README.md#save-a-drawing) opens and saves individual files with revocable grants. [Host](tests) and [guest](../kernel/tests/boot) tests exercise saving, reopening and recovery. [Two packaged editors](bundle/main.slurb) preserve both revisions through Save As. | Protection from uncooperative native writers, a walkthrough with installed Linux portals and larger guest files |
| D01 | [Approved launch](permissions.md#try-the-current-implementation), optional [saved accounts and approvals](permissions.md#saved-accounts-and-approvals), private preferences, scoped handles, [file and folder approvals](desk/README.md#give-an-installed-application-access), inspection, revocation and manual executable replacement. [Guest checks](../kernel/tests/boot) compare two users' drawings and interface sizes. | Recovery of a lost code, multi-volume operations and requests initiated by third-party apps |
| D02 | [Offline resolution](installation.md), app discovery, pins, directory copies and moves. [Two applications](../kernel/tests/models/offline.slurb) use incompatible providers with the same name. [Palette](installation.md#use-the-system-toolkit-or-ship-a-private-copy) runs with private and system toolkit libraries. | Runtime plug-ins and power-loss recovery for directory transfers |
| D03 | [Update and rollback](lifecycle.md), per-user data, explicit import, portable runs and removal. [Two guest boots](../kernel/tests/boot/lifecycle.slurb) check incompatible Notebook releases and actual bytes on disk. | Larger data sections, transactions spanning several program files and portable updates |
| D04 | [Sign-in and lock](desk/README.md#sign-in-and-lock), Files, Text, [Terminal and its modal editor](desk/README.md#use-terminal), per-tab grants, clipboard, document drop, revocation, [private editor drafts](desk/README.md#recover-unsaved-text), [Tasks](desk/README.md#recover-a-stalled-app), [Settings](desk/README.md#adjust-the-desktop), [notifications](desk/README.md#review-notifications) and the [screen reader](reader/README.md). | General audio and network controls depend on U04 services |
| D05 | [Response and recovery report](responsiveness.md) with per-point timings, mixer deadlines, background work, pressure and immutable application block trials. The file checker now advances one sector at a time. | The priority experiment exceeds the provisional build-time budget. Hardware input, audio and backed paging timings remain open. |

Work on graphics (D00) can proceed in parallel with the application milestones (D01 through D03). D04 brings them together in a desktop session. For each milestone, distinguish checks run on the development host from those run inside a SlurbOS guest.

## D00 · Graphics, input and application toolkit

**Agreed architecture.** Compile the same app source for SlurbOS, Linux and Windows. An app can run without a display. A [panel](presentation.md) owns controls independently of its presentation in a native window, an image or a SlurbOS workspace. The [window system](graphics.md) manages completed surfaces. Design the [public 2D and 3D APIs](rendering.md) together from the first step. Preserve a software desktop. See the [decisions](questions.md) for the reasons behind this direction.

**Dependencies.** Build on K05 memory accounting, K06 events, K08 processes and K09 channels. Start drawing and layout tests in memory while the window protocol evolves. The [guest toolchain](../IMPLEMENTATION.md#building-programs-in-slurbos) still builds single-module freestanding programs. The development host builds the multi-module desktop programs for SlurbOS with a static runtime. Keep both build paths covered. Coordinate text data with M09, timers and I/O with M10, image formats with M11 and native desktop services with [M14](../language/docs/roadmap.md#m14--desktop-media-and-devices).

| Step | Work | Evidence required to advance |
| --- | --- | --- |
| D00a · 2D and 3D contracts | Specify both public interfaces together, including common images, capabilities, resource lifetimes, completion and device loss. Separate off-screen drawing from display ownership. | Review a mixed 2D/3D frame and a software-only app against the same contracts. Keep the picture, paint, form and window scripts passing. Check stride, nested clips, cursor movement, exposure and refusal of an invalid multi-page presentation. |
| D00b · Window service | Negotiate connections and buffers, admit clients after startup, separate release from presentation, and support several windows per client. Add configure acknowledgements, minimize, maximize, restore, keyboard switching and a cancellable close. | Open two windows from one process and a third from another. Stall one client, flood motion, resize twice, send a late frame, then crash the stalled client. Check focus, final pixels, reclaimed handles and pages. Kill the compositor, recover the console and start a new session. |
| D00c · Scaled graphics and text | Build logical layout coordinates, fractional scale, text measurement, scalable glyphs, composition input and scrolling. Use a recorded clock and input stream. | At 100%, 125% and 200%, click either side of a shared edge, select accented text and compare the rendering and caret with expected positions. Test padded rows, missing glyphs, interrupted composition and a rejected resize. |
| D00d · Controls | Port the form and tally to panel and control classes, direct event handlers and shared commands. Add layout, menus, multiline editing, scrolling, owned dialogs and semantic nodes. | Store and capture object references. Reorder controls and repeat the form with keyboard, pointer and accessibility actions. Check one Save invocation per activation, moderate default sizing, enlarged text and stale references after removal. |
| D00e · First application | Build a drawing application with zoom and pointer tools with the new service and toolkit. | Verify focus isolation, edit and save outcomes, recovery from failed writes and behavior when a second app crashes during redraw. |

The [four supported uses](presentation.md) span D00a, D00b and D00d. Keep tests for programs without a display, embedded panels, movable windows and the SlurbOS workspace. Compare a form rendered with no display dependencies to the same panel after its presentation closes. The [workspace checks](../kernel/tests/boot/ui/workspace.slurb) cover a crash, split resizing and focus changes. The optional [live preview](guest/README.md#live-preview) gives the viewer a read-only snapshot after each completed edit. The independent split has no such connection.

### Native application checks

Develop the Linux and Windows adapters alongside D00b–D00d. Build the same form and custom viewport source for each native target. Give each executable the appropriate platform adapter and ABI. Use identical fonts, theme, logical size and recorded input when comparing client pixels. Check window decorations and system integration separately.

| Run | What must pass |
| --- | --- |
| SlurbOS guest | Launch independent clients. Pause one halfway through a redraw and move its window. The last submitted image stays intact. Continue typing in the other client, then resume the first and check its next completed frame. |
| Native Linux application | Launch the executable directly in a Linux graphical session. Open two host windows, switch focus to an unrelated host app and back, type composed text, dismiss a host close request and inspect the controls through the host accessibility service. |
| Native Windows application | Repeat the same scenario with the Windows executable. Verify both windows can resize independently, a scale change preserves text selection, and closing one leaves the other usable. |
| Hosted SlurbOS on each host | Run the SlurbOS session in one host window. Keep the existing scripts for internal focus, resize, crashes and console restoration. Report these results separately from both native application runs. |

Check that neither native host executable starts SlurbOS. On all native targets, insert a new control before the Order button, invoke the order by pointer and keyboard, and verify one handler invocation per activation. Place a Slurb control over a custom drawing area. Verify hit testing and clipping agree at the overlap. On SlurbOS, trace the window protocol and confirm that repainting sends surface updates without individual widget or mesh commands.

### Rendering work in parallel

The reference provider and [optional scene library](rendering.md#optional-scene-library) now run the [mixed viewport](viewer) on all three targets. Use the [joint tests](rendering.md#joint-acceptance-tests) to check a 2D image on a 3D object and controls over a viewport. Verify that removing 3D support leaves the software desktop usable. Qualify accelerated providers independently. A GPU driver is unnecessary for running the drawing app or validating the software desktop.

### First application test

Build a drawing app that works in software. The canvas and its tools should use the same window and event path as the form. Use explicit file grants on SlurbOS until the D04 picker exists. Keep file access out of the compositor.

1. Draw a freehand stroke. Compare a fast drag to a densely sampled one. Try a line and an eraser, undo a stroke as a unit, then redo it. Verify pixels along the canvas edges and under the toolbar.
2. Zoom around the pointer while keeping the same document point under it. Pan, then draw at 50%, 100%, 125%, 200% and 800%. Change the display scale independently. Zoom and pan must leave saved pixels unchanged.
3. Press inside the canvas and release outside it. Repeat while focus changes or the window closes. Cancel a preview and confirm there is no stuck tool, extra history entry or mark on the controls. Provide keyboard access to tools and zoom.
4. Open a second drawing. Modify one, cancel closing it, then try Save with insufficient space. Preserve the previous file and the dirty state. Retry and reopen the saved image. Delay a save, make another edit and confirm that only the saved revision becomes clean.
5. Move, overlap, minimize, maximize, restore and resize windows while another app is busy. Crash that app mid-redraw and verify the drawing is still usable. Repeat with larger text and high contrast.
6. Open the same native drawing twice, edit each copy, save one and try to save the other. Preserve both versions through Save As. Cancel a close conflict and verify the window still accepts edits.
7. Save a version 1 `.sdraw` file, export a PNG while the document is dirty and compare the exported pixels to the current revision. Reopen the editable file and retain unrecognized optional records on the next save. Refuse malformed or unsupported required records without losing the open document.
8. Open a PPM, add and rename a layer, submit Save As, change opacity while saving and check both the saved layer and a later PNG. Hide and reorder layers, delete one and undo. Verify the same document as a 3D texture. Check transparent PNG export against the guest file limit.
9. Drag the opacity slider to zero and halfway, inspect the page before release, then cancel. Repeat and release. Check that one undo restores the original pixels. Verify keyboard increments and accessible value changes at 100%, 125% and 200%.
10. Open an interlaced PNG as a texture and a transparent PNG as an editable layer. Save with a name that is already occupied. Keep both originals and save to a fresh name. Reopen the PNG and drawing on a second guest boot.
11. Start with a typed name. Browse, then cancel and verify that the name survives. Choose a path with accented characters, verify the document is untouched until confirmation and keep another window usable throughout.

The [guest application](guest/storage.slurb) uses `FileVersion` and `ReplaceFile` to publish the full encoded revision only if its file generation still matches. Grant distinct empty destinations for PNG and Save As. Check the title change and save another edit into the copy, then compare the original with the saved bytes. Test stale versions, unreadable source pages, successful shrink and full page recovery. The [small drawing client](../programs/sketch.slurb) continues to use a private staging grant and [transactional whole-file copy](../IMPLEMENTATION.md#file-requests).

### Verification and later work

Use the [test recipes](../kernel/tests/README.md) for the existing baseline. On a built host, `slurb run . --check corpus` runs the headless sessions. Compare [whole frames](../kernel/tests/models/windows.slurb), event order and semantic trees separately. Pin fonts, scale, locale and clock for reference images. Preserve a mismatch image, event trace and first differing frame. Run real host windows and guest input separately. A hosted test cannot qualify hardware timing or isolation.

For the new workloads record memory per window, idle wakeups, bytes copied, missed frames, input-to-display latency and background progress using the [D05 experiments](design.md#acceptance-experiments). Label a timestamp at submission separately when actual display timing is unavailable.

After D00, qualify larger outputs and mixed-scale monitors, extend the existing path renderer and international text support, and compare additional accelerated providers. Native host adapters under G1 have independent release checks in addition to hosted SlurbOS tests. The [distribution applications](../ROADMAP.md#everyday-applications) and the full permission, clipboard and screen reader workflows remain in D01–D04 and the distribution plan.

## D01 · Launch with explicit permissions

**Dependencies.** K07 object identity, K08 process isolation and [U01 local accounts](../ROADMAP.md#command-line-userland).

Launch an application with private state and a limited set of handles. Implement user-scoped grants on a protected file or installation directory. Support inspection, revocation and a manual replacement operation. Keep all authority checks functional without a package catalog or network connection.

**In the test image.** Follow the [console walkthrough](permissions.md#try-the-current-implementation) to install Draw and select a document. The [kernel test](../kernel/tests/permissions.slurb) checks live handles, folder boundaries, changed code, replacement and remount. The [graphical check](../kernel/tests/boot/ui/desk.slurb) verifies a read-only file and a writable folder, then revokes each. The host session and `vmware --permissions` exercise real launch commands. The [saved account check](../kernel/tests/boot/accounts.slurb) restarts the guest twice and moves its disk to a machine with another secret. Tests for links and additional volumes depend on those filesystem features.

**Acceptance.** Run the same application as two users. Allow one instance to edit a selected directory. Deny access from the other account, a copied application and an unrelated executable placed under that directory. Test an authorized rename, deletion and recreation at the same path, a move across volumes, a stale grant and a disk from another machine. Exercise links that leave the granted tree. Replace code during loading and verify that unapproved bytes never run with the old grants. Document the effect of revocation on a running instance.

## D02 · Install and load applications offline

**Dependencies.** D01 and a native loader that checks the signatures of imported symbols as specified in [M05](../language/docs/roadmap.md). Reuse the Linux test cases with a separate SlurbOS target profile.

Support standalone executables and self-contained application directories. Resolve private, system and explicitly shared libraries using the contracts embedded in each binary. Apply the default search order when no deployment manifest is present. Keep the application index rebuildable and report each library's resolved path in diagnostics.

**In the test image.** The [offline walkthrough](installation.md) uses a freestanding stack16 profile. The two hosted kernels validate the providers and the UEFI kernel executes the linked result. Built-in desktop programs use the static runtime. The [installed app test](../kernel/tests/boot/ui/installed.slurb) also runs class libraries resolved at launch.

**Acceptance.** Install two applications with incompatible libraries of the same name. Run both from an arbitrary working directory without network access. Remove a private provider and verify the permitted fallback. Install an incompatible private library at the same path and verify that the loader rejects it before initialization. Repeat with a transitive dependency and an incompatible suspension effect. Move one application, remove the other and delete the index. Direct launch must still work. Confirm that protected system imports cannot be replaced by bundled files.

## D03 · Update, migrate and remove

**Dependencies.** D02 and a tested storage replacement primitive.

Add separate per-user and per-release settings, persistent data and caches. Offer explicit import, data inspection, portable export and removal. A user-approved replacement can keep the installation's grants while changing the active release. Keep previous release data available for rollback.

**In the test image.** [Try Notebook](lifecycle.md#try-it-with-notebook) with a fresh volume. The hosted checks interrupt publication at four points. The guest runs importers that succeed, reject the input or exceed their time limit.

**Acceptance.** Use incompatible save formats with identical callable interfaces. Verify fresh defaults, successful import, an interrupted migration and rollback. Interrupt code replacement at every publication step. The loader must see a consistent release. Export one user's data and inspect the result for credentials, permission records, caches and another user's files. Deleting an installed app removes its code and launch entries. Deleting a portable copy also removes the data physically stored there.

## D04 · Make everyday desktop actions usable

**Dependencies.** D00–D03 and the [U01–U03 userland](../ROADMAP.md#command-line-userland). Integrate additional device controls as U04 services become available.

Provide graphical sign-in, locking and logout, a launcher, panel, window switcher, notifications, clipboard, drag and drop, file manager, trusted picker and permissions view. Run the U02 shell and U03 modal editor in a terminal emulator. Ship a separate graphical text editor for opening and editing documents directly from the file manager.

Expose display, keyboard, pointer, language, time, audio, network and accessibility settings. Support keyboard-only use, high contrast, screen magnification and a screen reader. Show the application requesting access, the resource, the allowed operation and how long it lasts. Include a task view with resource use and a safe way to stop an unresponsive application.

**In the test image.** Follow [Work with files](desk/README.md#work-with-files). The [settings test](../kernel/tests/boot/ui/preferences.slurb) changes scale and contrast and checks them across a restart. The [notification test](../kernel/tests/boot/ui/notifications.slurb) checks errors and quiet mode and operates enlarged window controls with a pointer. The [enlargement test](../kernel/tests/boot/ui/enlargement.slurb) uses both applications in a 200% split and checks the exact screen area of a stroke in both zoom modes. The [document test](../kernel/tests/boot/ui/desk.slurb) checks the resulting bytes at the console. The [recovery test](../kernel/tests/boot/ui/recovery.slurb) occupies every client slot before stopping the stalled process and saving a document in the surviving editor. The [two-boot editing test](../kernel/tests/boot/ui/modal.slurb) cuts power with two unsaved documents and checks that recovery preserves an external change.

**Acceptance.** From a fresh account, launch an offline editor, open a chosen file, save a copy, drag a second document into the editor, revoke access and relaunch. Demonstrate that unrelated documents remain inaccessible. Inspect a stalled application, close it and keep the desktop responsive. Repeat with a denied request and verify that recovery needs no policy-file editing or repeated permission dialogs. Record the user actions, prompts and outcomes.

The [reader session](../kernel/tests/boot/ui/reader.slurb) repeats the open, edit and save workflow with the caption reader and keyboard alone. Open the saved file in the terminal editor, make a change and verify that the graphical editor detects the external modification before overwriting it.

## D05 · Measure responsiveness, recovery and storage costs

**Dependencies.** D04, K05–K08, service diagnostics and the [architecture benchmarks](../kernel/architecture.md#evidence-for-architecture-changes).

Establish baselines before trying a scheduling boost, adaptive compression or deduplication. Run the [acceptance experiments](design.md#acceptance-experiments) with individual features enabled and disabled. Include low memory, full storage, a high-volume copy, a large build, continuous input and ongoing audio.

**Measured.** The [first report](responsiveness.md) uses a single CPU, Draw, the compositor, a self-hosted compiler and a synthetic software mixer. The [reproduction guide](../kernel/tests/response/README.md) also covers the hosted block-sharing and recovery comparison. The only scheduling variant with access to the observed ink runs in the test image.

**Acceptance.** Publish a reproducible comparison with latency percentiles, missed deadlines, background completion times, memory stalls, idle cost, disk savings and recovery results. Reject any configuration that loses data, leaks rights or starves background work. Enable optional optimizations by default only after they meet predefined performance budgets. Shipping the measured baseline remains a valid outcome.
