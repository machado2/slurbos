# SlurbOS desktop roadmap

**Current status.** The [kernel MVP](../kernel/MVP.md) has a framebuffer text console and keyboard input. One process at a time can claim a 1024 by 768 [screen](../IMPLEMENTATION.md#screen) and present rectangles of software-rendered pixels, in the guest's framebuffer or in a window on the Windows and Linux hosts. The kernel brings the console back when that process stops. That process receives keys and the pointer: the PS/2 mouse or VMware's absolute pointer in the guest, and the window's input on the hosts. It waits for input and messages together, so another program keeps running meanwhile. A first [toolkit](../IMPLEMENTATION.md#toolkit) draws rectangles and text in a font made for SlurbOS. It also offers labels, text fields, lists, check boxes and buttons, with keyboard navigation. A first [compositor](../IMPLEMENTATION.md#windows) shows programs in overlapping windows that share their surfaces with it, with focus, moving, resizing and closing, and it carries on when one of them crashes. All graphical desktop milestones below are planned. The [distribution roadmap](../ROADMAP.md#everyday-applications) lists the applications that will use these services and the tasks they must support.

Work on graphics (D00) can proceed in parallel with the application milestones (D01 through D03). D04 brings them together in a desktop session. For each milestone, distinguish checks run on the development host from those run inside a SlurbOS guest.

## D00 · Graphics, input and application toolkit

**Dependencies.** K06 event delivery, K08 isolated processes and K09 interprocess communication. Prototype rendering and input against recorded events on the development hosts.

Build a display service and compositor that accept surfaces from isolated applications. Start with software rendering, fonts, text layout, damage tracking, clipping and display scaling. Route keyboard, pointer and scroll events to the appropriate window. Add focus, move, resize, minimize, maximize and close operations. Provide a Slurb GUI toolkit with layouts, menus, buttons, lists, text fields, dialogs, keyboard navigation and an accessibility tree.

**Acceptance.** Open two independent graphical programs. Overlap and resize their windows, switch focus and verify that only the focused window receives typed text. Compare rendered output at two scales. Stop a client during redraw and keep the other window usable. Restart the graphical session from the text console.

## D01 · Launch with explicit permissions

**Dependencies.** K07 object identity, K08 process isolation and [U01 local accounts](../ROADMAP.md#command-line-userland).

Launch an application with private state and a limited set of handles. Implement user-scoped grants on a protected file or installation directory. Support inspection, revocation and a manual replacement operation. Keep all authority checks functional without a package catalog or network connection.

**Acceptance.** Run the same application as two users. Allow one instance to edit a selected directory. Deny access from the other account, a copied application and an unrelated executable placed under that directory. Test an authorized rename, deletion and recreation at the same path, a move across volumes, a stale grant and a disk from another machine. Exercise links that leave the granted tree. Replace code during loading and verify that unapproved bytes never run with the old grants. Document the effect of revocation on a running instance.

## D02 · Install and load applications offline

**Dependencies.** D01 and a native loader that checks the signatures of imported symbols as specified in [M05](../language/docs/roadmap.md). Reuse the Linux test cases with a separate SlurbOS target profile.

Support standalone executables and self-contained application directories. Resolve private, system and explicitly shared libraries using the contracts embedded in each binary. Apply the default search order when no deployment manifest is present. Keep the application index rebuildable and report each library's resolved path in diagnostics.

**Acceptance.** Install two applications with incompatible libraries of the same name. Run both from an arbitrary working directory without network access. Remove a private provider and verify the permitted fallback. Install an incompatible private library at the same path and verify that the loader rejects it before initialization. Repeat with a transitive dependency and an incompatible suspension effect. Move one application, remove the other and delete the index. Direct launch must still work. Confirm that protected system imports cannot be replaced by bundled files.

## D03 · Update, migrate and remove

**Dependencies.** D02 and a tested storage replacement primitive.

Add separate per-user and per-release settings, persistent data and caches. Offer explicit import, data inspection, portable export and removal. A user-approved replacement can keep the installation's grants while changing the active release. Keep previous release data available for rollback.

**Acceptance.** Use incompatible save formats with identical callable interfaces. Verify fresh defaults, successful import, an interrupted migration and rollback. Interrupt code replacement at every publication step. The loader must see a consistent release. Export one user's data and inspect the result for credentials, permission records, caches and another user's files. Deleting an installed app removes its code and launch entries. Deleting a portable copy also removes the data physically stored there.

## D04 · Make everyday desktop actions usable

**Dependencies.** D00–D03 and the [U01–U03 userland](../ROADMAP.md#command-line-userland). Integrate additional device controls as U04 services become available.

Provide graphical sign-in, locking and logout, a launcher, panel, window switcher, notifications, clipboard, drag and drop, file manager, trusted picker and permissions view. Run the U02 shell and U03 modal editor in a terminal emulator. Ship a separate graphical text editor for opening and editing documents directly from the file manager.

Expose display, keyboard, pointer, language, time, audio, network and accessibility settings. Support keyboard-only use, high contrast, screen magnification and a screen reader. Show the application requesting access, the resource, the allowed operation and how long it lasts. Include a task view with resource use and a safe way to stop an unresponsive application.

**Acceptance.** From a fresh account, launch an offline editor, open a chosen file, save a copy, drag a second document into the editor, revoke access and relaunch. Demonstrate that unrelated documents remain inaccessible. Inspect a stalled application, close it and keep the desktop responsive. Repeat with a denied request and verify that recovery needs no policy-file editing or repeated permission dialogs. Record the user actions, prompts and outcomes.

Repeat the open, edit and save workflow with a screen reader and keyboard alone. Open the saved file in the terminal editor, make a change and verify that the graphical editor detects the external modification before overwriting it.

## D05 · Measure responsiveness, recovery and storage costs

**Dependencies.** D04, K05–K08, service diagnostics and the [architecture benchmarks](../kernel/architecture.md#evidence-for-architecture-changes).

Establish baselines before trying a scheduling boost, adaptive compression or deduplication. Run the [acceptance experiments](design.md#acceptance-experiments) with individual features enabled and disabled. Include low memory, full storage, a high-volume copy, a large build, continuous input and ongoing audio.

**Acceptance.** Publish a reproducible comparison with latency percentiles, missed deadlines, background completion times, memory stalls, idle cost, disk savings and recovery results. Reject any configuration that loses data, leaks rights or starves background work. Enable optional optimizations by default only after they meet predefined performance budgets. Shipping the measured baseline remains a valid outcome.
