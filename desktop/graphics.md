# Slurb graphics and window system

**D00 design.** A Slurb program can run with no display. An app can render off screen, use native windows on SlurbOS, Linux and Windows or present in a [SlurbOS workspace](presentation.md#a-slurbos-workspace). The [toolkit](toolkit.md) draws controls inside each application. The compositor receives finished surfaces. The [graphics decisions](questions.md#decisions) require public 2D and 3D APIs designed together and a desktop that works entirely in software. The [rendering plan](rendering.md) proposes their common contracts.

## Starting point

The [screen and input calls](../IMPLEMENTATION.md#screen) grant one process a 1024 × 768 display, keyboard and pointer. The SlurbOS [compositor](../programs/compositor.slurb) is a user program. The [session launcher](../kernel/core/jobs.slurb) can start the desktop alone and give clients an introduction port as the user opens them. See [Open apps in one session](README.md#open-apps-in-one-session). In floating mode the service accepts connections while running, supports up to four clients and eight windows in total, and keeps private snapshots of completed content. Resource limits can reduce those counts. The shell can also start [a split workspace](../programs/compositor/workspace.slurb) with two clients in independent processes.

On Linux and Windows, [the Slurb application sources](apps) use [native adapters](native) for independent top-level windows, the [software renderer](graphics) for pixels and the [toolkit](gui) for controls. In the UEFI guest the [static application port](guest/README.md) runs the same Draw, Coffee and viewer code with protocol 1. The hosted OS is a separate executable. Its [small drawing client](../programs/sketch.slurb) shares [brush geometry](shared/brush.slurb) with the class-based app and runs in the UEFI guest too.

Follow the [run guide](README.md) to exercise both paths. The standalone picture, layers, paint, form and multi-window scripts remain regression fixtures. The [implementation report](../IMPLEMENTATION.md#windows) describes the current protocol. The design below also covers extensions beyond this version.

## Native windows and controls

Consider a model editor with a toolbar, a 3D viewport and a panel for editing dimensions.

1. **G1 · Where it runs.** In the hosted OS the host sees one SlurbOS desktop. All its application windows live inside that desktop. With a native adapter the editor is itself a Linux or Windows application. It appears independently in the host's window switcher, can sit beside other applications and receives input through the host.
2. **G1a · Who defines a button.** The Slurb toolkit implements the editor's buttons, fields and menus. Each target uses the same `Button` class, layout and `OnClick` behavior. Controls share a drawing target with the 3D viewport.
3. **G2 · Where the work runs.** The editor handles control events and composes the scene and overlays into its own window surface. The platform window system places that surface alongside windows from other apps.

| Choice for standard controls | What it buys | What the toolkit must handle |
| --- | --- | --- |
| Wrap host controls | Familiar host behavior, built-in editing and some accessibility integration where available | Different layouts and event ordering across targets. A control the host lacks needs a custom implementation. A transparent toolbar over a 3D view may need its own composition path. SlurbOS still needs controls of its own. |
| Draw Slurb controls | Shared layout, input behavior and styling. A toolbar, selection outline and 3D view can share the same image and clipping rules. | Implement text editing, focus, keyboard behavior and rendering. Bridge system text composition, assistive services, clipboard, drag and drop, scaling, themes and platform shortcuts on each target. |

**System integration.** Keep trusted file pickers and permission prompts in the system. Slurb controls the pixels within the client area. The host can still restrict global shortcuts, window placement, activation, capture and device access. Report such limits through the window adapter.

## What crosses the process boundary

| G2 option | What the editor sends | Strength | Cost |
| --- | --- | --- | --- |
| Application rendering | A completed image or a shareable surface with completion information, plus changed bounds | The app can mix standard controls, custom drawing and 3D. A stalled app can leave its last frame on screen. A toolkit upgrade can ship with one app. | Per-window buffers, potentially duplicated caches, and copies on the initial software path. |
| Shared rendering | A batch such as draw these glyphs, blend this image and draw these paths | Small commands can describe a large repaint. Several clients may reuse cached fonts and images. | The service must validate, version, schedule and recover drawing work. A new effect needs protocol support or an embedded surface. A stalled service can affect every client. |
| System widget service | Create a button, update its enabled state, embed a viewport, notify the app on click | Standard controls behave consistently and the service can expose their semantics directly. | The app and service must agree on state, ordering, lifetime and custom controls. Interactive overlays spanning the viewport and widgets require coordination. |

**Decision G2.** Application rendering lets the compositor move a window while its app is busy. The compositor only needs the last completed surface, its geometry and the window state. A shared toolkit library can provide the same controls to every app. A GPU driver or rendering service may still execute graphics commands for an app through a separate interface. Accessibility clients receive the [semantic tree](toolkit.md#controls-and-accessibility) through an authorized service independently of presentation.

**Experiment.** Repaint a blinking caret, scroll a long list, then rotate a model under a toolbar. Compare bytes copied, command volume, per-process and shared memory, CPU time and input latency. Pause one app halfway through a draw and verify the other windows and compositor remain usable. A 640 × 480 full image costs 1,228,800 bytes per copy. A 2 × 18 caret rectangle costs 144 bytes before row padding. Measure actual transfers because the current row-based path can copy much more.

## Component boundaries

| Component | Responsibility |
| --- | --- |
| Application | Own documents and app state. Use the toolkit, draw directly, or combine a custom canvas with controls. |
| Graphics library | Supply 2D drawing, text and 3D rendering interfaces with shared image and lifetime rules. Support off-screen targets for tests, export and print preparation. |
| Window library | Open one connection per application instance, manage multiple windows, deliver events and acquire drawing buffers. Keep device and transport details private. |
| SlurbOS compositor | Own the display, keyboard and pointer, order and clip surfaces, draw the pointer and window frames, manage focus and capture, schedule presentation and dispose of failed clients. |
| Desktop shell | Provide the launcher, panel, switcher and preferences. Request actions through the session interface. A shell restart should leave client connections intact. |
| Kernel and display adapter | Restrict display and device access to the authorized session, transfer handles, enforce mapping and resource limits, copy to the output and restore the console on owner loss. |

Today the first caller can claim a free screen. Add a session-specific display right before supporting arbitrary applications. Keep widget types, colors and menu policy in user space. Opening a window grants no global input feed, screen capture or access to other windows. The [permission model](permissions.md) governs those operations.

### Running on Linux and Windows

Coordinate the native Linux adapter with [M14](../language/docs/roadmap.md#m14--desktop-media-and-devices) and qualify Windows independently. Compile the same source for each target. Keep host imports out of freestanding images and desktop dependencies out of console binaries. The current X11 adapter assumes 100% scale. Win64 reports per-window DPI. Add a capability query for the remaining services. If an operation is unavailable, return a specific failure or use a documented fallback.

The native adapters translate window lifecycle, input, scale and presentation between the toolkit and the host. The host desktop manages stacking, activation and decorations according to its own rules. SlurbOS supplies its own compositor. The [SlurbOS channel protocol](#window-protocol) stays private to that adapter. A native host app runs without a SlurbOS session, and the existing hosted OS continues to exercise the SlurbOS compositor.

## Drawing a frame

1. Acquire a frame for the current window configuration. It carries the target extent, scale, writable area and repaint request. A memory image supplies the same drawing interface without a window.
2. Draw in logical units. Save and restore the current transform and clip. Nested clips intersect. Support fills, outlines, lines, images and positioned glyph runs first. Add paths with curves, winding and even-odd fills, stroke widths and joins, gradients, antialiasing and image filters as separate testable operations.
3. Submit the frame once with its changed area, called *damage*. Drawing individual widgets requires no channel traffic. Abandoning a frame leaves the previous image visible.
4. The compositor updates its stored content, repaints affected output regions from back to front, adds decorations and the cursor, then presents the result. Moving a window damages both its old and new bounds. A newly uncovered client can remain asleep.

Start with opaque top-level surfaces. Keep the existing output format of 32-bit `0x00RRGGBB` pixels. The native graphics library uses premultiplied `0xAARRGGBB` images with source-over blending in the stored 8-bit channels. A color-managed path remains future work. Treat the unused byte of opaque data as opaque on import. Test fully transparent and fully opaque colors, successive blends and padded rows. Convert to the output's byte order only at the device boundary.

Use half-open rectangles and signed origins. Convert shared logical edges consistently for layout and hit testing. Round damage outward after accounting for antialiasing, stroke and filter extent. Check dimensions, stride and byte offsets before access. `Present` accepts packed rows. `PresentRows` takes an additional byte stride from four times the width through 4,096, in multiples of four. The client can point at the first changed pixel of its existing image. Both calls validate the complete source before updating the screen.

**Current application path.** [Slurb Draw](apps/session.slurb) keeps a canvas per window. For an active pointer move it projects the image-space edit into the viewport, clips the board to that area and calls `Desktop.Update`. A moving line invalidates the union of its old and new previews. Panning can expose the entire viewport. An exposure, resize or control change can request a full redraw.

```slurb
let area = current.App.DrawMotion(ref current.Back);
desktop.Update(current.Host, current.Back.View(), area);
```

The display adapter packs only clipped rows and columns, allowing padded image strides. The call finishes reading the application image before returning. The [guest toolkit](../programs/toolkit/image.slurb) can also draw off-screen, using explicit pitches and a stack of nested clips. Both the small client and the [guest application adapter](guest/port.slurb) submit horizontal bands. A future acquired frame would additionally track drawable configuration, cancellation and asynchronous ownership.

The [path renderer](rendering.md#paths-and-gradients) uses explicit local transforms and premultiplied paint. The same `Image` can hold a pixel document, an antialiased path or a completed 3D pass. [Draw](drawing.md) saves document pixels at the page resolution, independent of the screen scale, zoom and any controls painted on top.

### Scale and displays

Keep physical output pixels, window-local logical units and image pixels distinct. An 800 × 600 logical view at 125% needs 1000 × 750 pixels. Apply the inverse mapping to input once. Lay out text and rasterize glyphs at the chosen scale. Scale controls, icons, spacing and text together when the user enlarges the interface.

First exercise 100%, 125% and 200% on simulated outputs, including an odd width and adjacent controls sharing an edge. Then replace the fixed display constants and packed 10-bit pointer coordinates in the kernel adapters. Add output discovery, mode changes and multiple monitors with independent scales. Choose one scale for a spanning window, based on its largest visible area, retaining the previous scale on ties. On unplug, restore a reachable title bar on a surviving output. A scale change follows the resize protocol below.

Native windows use one rounded percentage for the entire interface, including initial client bounds. [Windows](native/windows.slurb) uses the window DPI, corrects the initial client size on the placement monitor and queues the DPI of each move before the resulting resize. [X11](native/linux.slurb) reads the logical [Xft.dpi resource](https://doc.qt.io/qt-6/highdpi.html#configuring-x11) on its display connection. A value of 120 gives 125% scaling. This setting is the default across the X display. An absent or malformed resource falls back to 100%. The adapters currently limit native scaling to 50–400%. Apps can still render off screen without connecting to either display.

The [X11 monitor adapter](native/monitors.slurb) accepts `SLURB_OUTPUT_SCALES=eDP-1=150,HDMI-1=100` for monitors with those names. Get the names from `xrandr --listactivemonitors` where available. Each entry sets a display percentage from 50 through 400. `*=125` sets a fallback for other named outputs. Unlisted outputs use Xft.dpi by default. Unsupported servers or missing libraries leave that default in place. The adapter loads the [RandR monitor interface](https://codebrowser.dev/gtk/include/X11/extensions/Xrandr.h.html#556) only when configured. On map and configure events it checks the [client's root coordinates](https://www.x.org/archive/current/doc/xorg-docs/icccm/icccm.pdf#page=45) and chooses the monitor with the largest overlap. Equal coverage preserves the previous scale. During initial placement the primary monitor breaks ties. No monitor setting is written to the X server.

`Desktop.SetDisplayPercent(peer, 150)` supplies a display value for just that view. Use zero to resume following the latest native setting. Changes to this override can coalesce before the next input dispatch. A display change and a whole-application enlargement are independent even if their product hits the 400% limit. `slurb run desktop/tests input` checks simultaneous peer scales, override reset, closed views, queued Windows moves, synthetic X11 monitor boundaries and local X11 scaling where available. The development runs used one physical desktop per host. Physical transfers between different monitors, display disconnects and multi-output SlurbOS hardware remain unverified.

## Window protocol

### Protocol 1 in SlurbOS

[UiConnect](../programs/toolkit/window.slurb) sends the version and a reply endpoint to the port. A successful reply carries the request endpoint, window limit and maximum size. The client then offers an event endpoint on its own connection. The separate reply channel lets the client wait for release without recursively dispatching input. The [transport](../programs/compositor/transport.slurb) uses nonblocking sends and `TryPass` for handle transfers.

The per-connection limit at byte 3 of the welcome message is eight for ordinary sessions, including `desktop`, and one in a preset workspace. The service also caps aggregate live surfaces at eight or two respectively. `Port.Desktop.ViewLimit()` reports the adapter's limit. The limit does not reserve memory. Admission can still fail if the compositor cannot allocate the buffers.

The three hello bytes are kind 1, major 1 and the maximum minor version. The reply confirms the selected minor at offset 2. Reader-aware clients request 1.3, then retry 1.2, 1.1 and 1.0 if an older service closes the hello without accepting it. A 1.1 Create adds a two-byte minimum pane width after the title. The service checks that this is between one and the preferred width. The compositor checks whether the two surfaces fit before splitting. This hint does not constrain independent host window managers.

The [keyboard service](../programs/compositor/keyboard.slurb) sends a kind 16 event. From minor 2 the mode at byte 10 is 4 for physical keys. The first value is the position token, the second is the layout number times 16 plus the Shift, Caps Lock, Control and right Alt bits. The driver latches modifiers when it queues the press. Mode 3 cancels a pending accent. [Client code](guest/keys.slurb) translates text and keeps control shortcuts on their original keys. Older clients continue receiving the US byte in mode 0.

Kind 23 on minor 2 and later carries the interface scale and contrast setting. From minor 3 the compositor can ask the focused client for a [reader announcement](reader/README.md) with kind 24. Its first 16-bit field encodes the review command times four plus the typing mode. The second is a nonzero focus epoch. Mode zero withdraws the request and clears the client’s reader state.

A kind 8 reply carries slot, generation and epoch in bytes 1 through 7. Byte 8 is the zero-based part number with bit 7 set on the final part. Each nonfinal part carries 55 bytes. The compositor accepts up to four consecutive parts with at most 220 UTF-8 bytes. It checks the connection, current window, generation and epoch again as each part arrives. Focus changes discard incomplete replies. [Captions](../programs/compositor/caption.slurb) are local. A host voice needs separate consent.

The server creates a staging allocation and a private copy at the requested maximum size. It returns a slot, generation, initial configuration serial and the mapped object's handle. The stride is four times the maximum width. [Submit](../programs/compositor/surface.slurb) receives one little-endian record per update. Ranges are half-open. Version 1.0 carries 18 bytes. Version 1.1 adds four bytes for the affected columns.

| Offset in bytes | Size | Field |
| ---: | ---: | --- |
| 0 | 1 | Request kind 4 |
| 1 | 1 | Window slot belonging to this connection |
| 2 | 4 | Generation, changed on slot reuse |
| 6 | 4 | Configuration serial, initially 1 |
| 10 | 4 | Consecutive positive frame sequence, initially 1 |
| 14 | 2 | First damaged row |
| 16 | 2 | Row just past the damaged area |
| 18 | 2 | First damaged column in 1.1 |
| 20 | 2 | Column just past the damaged area in 1.1 |

Validate the identity, sequence, configuration and rectangle before copying. A first frame for a serial must cover the whole image. The server consumes an in-order sequence even when the configuration or rectangle is rejected. The 11-byte release includes identity, sequence and a status of 0 for accepted, 1 for an invalid region, 2 for stale configuration or 3 for out of order. The previous image survives a rejection. Release permits reuse before the output is recomposed. It supplies no display timestamp.

Request 7 updates a window title. It carries the same slot and generation as Submit, then a one-byte length at offset 6 and up to 40 title bytes. The compositor checks the sender and ignores stale identities. It repaints the affected title bar or the shared workspace strip. Changing the title never changes the application's file grants.

The server preserves the committed image while resizing. The client acknowledges a configure by sending the first full frame for its serial. A close request can be ignored, canceled or answered by destroying the window. The transport merges consecutive compatible motion or configure events and disconnects a peer that cannot drain its bounded backlog. Loss of a client retires just that connection's windows.

### Protocol extensions

Use a versioned, capability-scoped connection. Bootstrap it with the launcher, then let a running session admit and remove clients. Route by connection and window identity. One process may have multiple top-level windows and owned dialogs. The server assigns a generation on reuse so delayed messages cannot target a replacement.

| Exchange | Contract |
| --- | --- |
| Connect → capabilities | Agree on a compatible protocol version, formats, sizes, event types and limits. Refuse an incompatible client before allocating surfaces. |
| Create → configure | A client requests a size, constraints and role. The server selects bounds, scale and a configuration serial, and offers a checked buffer. Validate any owner relationship on this connection. |
| Acquire → submit | The client writes a free buffer, then sends its identity, configuration, frame sequence and damage. The first frame of a new configuration covers the full surface. |
| Submit → release | After copying the accepted pixels the server releases the buffer for reuse. A rejected submission retains the last good image and gives the client a defined retry or disconnect outcome. |
| Frame opportunity | Coalesce redraw requests and offer work when the output can use it. A release only permits reuse. Report actual display timing separately where the device can measure it. |
| Configure again | Keep the last completed image clipped to the new bounds, filling exposed gaps. Coalesce superseded sizes. The first complete submission for the current serial acknowledges the configuration and switches the image. Retire stale buffers even when their frames are skipped. |
| Close requested → cancel or destroy | Allow an unsaved document to defer the answer. Destroy only the requested window and its owned popups. Keep other windows alive. Provide a separate user action for terminating a stalled process. |

The [process channels](../kernel/core/processes.slurb) carry four messages of up to 64 bytes, with one optional handle per message. A future rectangle protocol can fit a 20-byte header, a 32-bit buffer ID and one 16-byte damage rectangle in 40 bytes. Version it separately from protocol 1. Bound and validate longer text separately. Reserve handle capacity for transfers and cleanup. The sixteen-slot process table also limits channel pairs.

### Buffer ownership and memory

Start with one server-allocated shared staging buffer per window and a private compositor copy of the last committed pixels. After submission the well-behaved client waits for release before writing again. Take metadata from the validated message and known allocation. A writable alias can still change shared bytes, so use only the private copy for exposure and subsequent composition. A read-only alias cannot freeze other writers. Require kernel-enforced ownership transfer or immutable snapshots before allowing direct display from a client buffer.

Validate a submission in full and secure storage before changing the visible image. If a copy can fail partway, stage it privately before publishing. Explicitly unmap retired aliases. Closing the transferred handle alone leaves the mapping live. Charge buffers, old and new sizes during resize, private copies and scratch separately. Refuse an unaffordable resize while preserving the old window.

| Tightly packed 32-bit image | Bytes | 4 KiB data pages per copy |
| --- | ---: | ---: |
| 640 × 480 | 1,228,800 | 300 |
| 1024 × 768 | 3,145,728 | 768 |
| 1920 × 1080 | 8,294,400 | 2,025 |
| 3840 × 2160 | 33,177,600 | 8,100 |

One [shared allocation](../IMPLEMENTATION.md#managing-user-memory) currently holds at most 1,022 data pages. The shared pool is capped at a quarter of managed RAM. The compositor currently has a [4,096-page allowance](../build.slurb). Start with small windows. To support larger ones, compare row bands against larger shared objects, adjust private and mapping budgets, and test refusal under the 256 MiB VM profile. Compare today's allocation at the maximum size with allocation at the negotiated size. Adding a second staging buffer requires evidence that reduced stalls justify the memory.

The [process quota](../kernel/core/processes.slurb) counts mapped aliases as well as private pages. For one staging buffer and one private copy, budget the following page counts before code, stack, state and scratch. Round each image up to a whole page separately.

| Scenario | Output canvas + two copies per window | Total pages |
| --- | --- | ---: |
| Form at 400 × 368 and tally at 280 × 168 | 768 + 2 × (144 + 46) | 1,148 |
| Add a third client at 320 × 240 | 768 + 2 × (144 + 46 + 75) | 1,298 |
| Form at 640 × 480 and tally at 480 × 360, third client closed | 768 + 2 × (300 + 169) | 1,706 |
| Keep that last pair while preparing a 400 × 368 replacement for the form | 1,706 + 2 × 144 | 1,994 |

**Proposed tighter budget test.** Limit the compositor to 1,800 pages for pixel storage. In the last scenario even shrinking the form would exceed the budget if it required a fresh pair. Reuse sufficient existing storage once safe, retaining the original stride, or refuse the resize before changing the active configuration. Force the allocation failure separately. Check that the old frame, hit testing and focus still agree, the other client keeps receiving input, and closing the windows returns mapping and shared allocation counters to baseline.

## Input, progress and recovery

- The compositor hit-tests front to back. A press raises and focuses an eligible window. Capture continues through motion outside its bounds until release or explicit cancellation. Send signed local coordinates. Cancel capture on removal, session lock or device loss.
- Route keys and composed text only to the focused window. Send focus transitions explicitly. Keep key down, key up, modifiers, repeat, text composition, pointer buttons, motion and scrolling distinct. Reserve system shortcuts at the session boundary. The console's Ctrl+C interrupt needs a separate recovery gesture during desktop use so applications can offer Copy.
- Keep a bounded 32-message event queue per client. Merge consecutive motion with unchanged buttons and superseded configurations. Preserve ordered key, text, button, focus and release events. Bound work per client and alternate input, client readiness and frame deadlines. If a peer cannot drain critical events, cancel its interaction and disconnect it cleanly.
- On client loss, remove its windows, release resources, repaint uncovered areas and select a surviving focus target. On compositor loss, invalidate all session identities, wake blocked clients and return to the console. Initially support restarting the session from there. Live application reconnection would need its own recovery contract.

## 2D and 3D in one window

Design both interfaces in D00a. The [mixed rendering example](rendering.md#one-frame-in-a-model-editor) exercises a 3D image under a 2D overlay and ordinary controls. The compositor receives one completed surface for the window. A software desktop must launch, draw and handle input with all 3D providers disabled. A program that needs unavailable 3D features gets a capability error and can keep its ordinary controls active.
