# Running the Slurb desktop prototypes

[Slurb Draw](apps/draw.slurb), the [coffee order and counter](apps/coffee.slurb) and the [3D viewer](viewer/main.slurb) share their Slurb controls, fonts and rendering code across Windows, Linux and a UEFI SlurbOS guest. Each target supplies its own window adapter. The hosted OS remains a separate way to exercise the smaller freestanding clients and compositor.

[Watch Draw and the 3D viewer together](examples/workspace.mp4) or [try it in SlurbOS](#split-workspace). The 41-second recording shows a completed stroke, undo, rotation, resizing and closing one program while the other stays open.

To install an application in SlurbOS, see [offline application folders](installation.md). The [Notebook walkthrough](lifecycle.md) shows how to update an app, import old data, roll back and create a portable SlurbOS copy.

## Portable examples

`python desktop/bundle.py` builds and verifies a local package for the current host after the compiler has been built. On Linux use `python3`. Extract the whole archive into a writable folder. The apps load the Slurb runtime and libraries from beside their executable. They need no compiler or separately installed fonts.

| Host | Local archive | Open the editable example from the extracted `SlurbDesktop` folder |
| --- | --- | --- |
| Windows x64 | `build/windows/slurb-desktop-windows-x86_64.zip` | `.\Apps\draw.exe .\Examples\Cove.sdraw` |
| Linux x86-64 | `build/linux/slurb-desktop-linux-x86_64.tar.gz` | `./Apps/draw ./Examples/Cove.sdraw` |

Use Ctrl+Shift+S to make an editable copy. Open the same file with `Viewer/viewer` to see your drawing on a cube. `Examples` also contains a three-layer Cove drawing and eight PNGs rendered in Slurb, showing both themes, the Save As prompt, enlarged controls, a menu, the layer panel, the textured cube and the [vector harbor](graphics/examples/harbor.slurb). The archive includes the [program and panel examples](#programs-and-panels) in `Worker`, `Panels` and `Greeting`. Try `./Panels/paired Bia Ana paired.png` or `.\Panels\paired.exe Bia Ana paired.png`. Choose unused paths for the PNG examples. The [packager](bundle.py) extracts its own archive, runs the three desktop apps and the no-display examples from outside their program directories and checks the rendered pixels before publishing.

Use `python desktop/bundle.py --native` in a graphical session to compare the interactive greeting with an off-screen form and open one disposable document in two separate copies of packaged Draw. The [window test](check_bundle.py) edits both versions, cancels and accepts Save As, checks the two titles and verifies which file receives the next edit. It repeats with the suggested copy name already occupied, verifies that the earlier copy survives and types a different name.

## Programs and panels

The [presentation guide](presentation.md) compares workers, panels, windows and workspaces. The following programs exercise progressively more of the system. Run the build commands from the repository root. Substitute `python3` on Linux. Each executable is in `build/slurb` under its own package. Add `.exe` on Windows.

| Build | Run in that output directory | Result |
| --- | --- | --- |
| `python compiler/driver.py build desktop/examples/events` | `./worker` | A timer and pipe produce `ready` with no GUI dependency. |
| `python compiler/driver.py build desktop/examples/offscreen` | `./snapshot Ana greeting.png` | The form handles Enter and writes a PNG with no display. |
| Same off-screen build | `./paired Bia Ana paired.png` | Two forms share an image. Only the active one displays its input focus. |
| `python compiler/driver.py build desktop/examples --target greeting` | `./greeting Greeting after.png` | Enter a name, press Enter and close the presentation. `Main` then saves the same panel as a PNG. |

On a fresh SlurbOS guest, use `screen`, `run snapshot` and `screen` again. The form handles Enter and prints its PNG size and checksum. Both screen checks report `no frame shown`. To keep a copy use `touch card` and `runrw snapshot card`. The [guest example](guest/README.md#a-form-without-a-window) refuses to overwrite an occupied file.

## Windows and Linux

Start with the [repository prerequisites](../README.md#run-slurbos). Run the following in the repository root. On Linux use `python3`, a 24-bit TrueColor X11 display with BGRX storage, and the X11 runtime library. The Windows adapter uses Win64 and per-monitor DPI calls. Draw, Coffee and the viewer use `windowed = true` in their manifests so they launch without an extra Windows console. Keep the built shared libraries next to the executable.

```text
python compiler/driver.py build desktop/apps --target draw
python compiler/driver.py build desktop/apps --target coffee
```

| App | Windows PowerShell | Linux |
| --- | --- | --- |
| Draw | `.\desktop\apps\build\slurb\draw.exe` | `./desktop/apps/build/slurb/draw` |
| Form and counter | `.\desktop\apps\build\slurb\coffee.exe` | `./desktop/apps/build/slurb/coffee` |

Open a `.sdraw`, PNG or binary PPM file by passing its path to Draw. Add `--contrast` for high contrast. A new drawing starts with 640 × 432 opaque white pixels. Select a tool, choose an ink swatch, then drag inside the page. A stroke creates one undo entry on release. Escape, lost capture or a resize cancels the preview. Wheel zoom anchors the page under the pointer. Display scaling and page magnification are independent.

Press **Ctrl+Shift+I** in Draw, Coffee or the viewer to enlarge text, icons, controls and spacing together. Repeat to cycle through 125%, 150%, 175%, 200% and 100%. This changes all windows in the same app for this run. [Installed Draw](permissions.md#try-the-current-implementation) also remembers the scale between launches for each user and release. Windows and Linux also accept an initial percentage in `SLURB_UI_SCALE` from 100 through 200. The host display scale still applies. [Per-monitor scaling](graphics.md#scale-and-displays) follows Windows automatically. For X11 you can also set `SLURB_OUTPUT_SCALES=eDP-1=150,HDMI-1=100` using your monitor names. On a small screen, open **More** to reach file commands. The wheel and the zoom buttons still control the page.

Click the [zoom percentage](examples/scale-zoom.png) or press **Z**. Choose **Actual pixels** to put each drawing pixel on one screen pixel at 100%. **Match tools** scales the page with the interface and underlines the percentage. Both commands recenter at 100%. **Fit page** frames the whole drawing where the zoom limits allow it. These controls change only the view.

| Task | Native Windows and Linux | SlurbOS `studio` |
| --- | --- | --- |
| Pencil, line, eraser, pan | P, L, E, H | P, L, E, H |
| Smaller or larger brush | [ or ] | [ or ] |
| Zoom out or in | − or +, wheel | − or + |
| Zoom menu | Z or click the percentage | Z or click the percentage |
| Reframe page | F to fit, 0 for actual pixels, M to match tools | F to fit, 0 for actual pixels, M to match tools |
| Undo, redo | Ctrl+Z, Ctrl+Y | Ctrl+Z, Ctrl+Y |
| Show or hide Layers | Ctrl+Shift+L | Ctrl+Shift+L |
| Enlarge the interface | Ctrl+Shift+I | Ctrl+Shift+I |
| New, open | Ctrl+N, Ctrl+O in separate windows | Ctrl+N and Ctrl+O from the desktop. Standalone launches use the supplied grants. |
| Save | Ctrl+S | Ctrl+S with a document grant |
| Save As | Ctrl+Shift+S to a new file | Click Copy if the launcher supplied an empty `COPY` file. |
| Export PNG | Ctrl+E | Ctrl+E with an export grant |

New drawings default to the [Slurb drawing format](drawing.md). An existing P6 drawing keeps its encoding until you edit layers. An explicit `.ppm` name selects P6 on first save or Save As. Export PNG writes a separate file. It never clears unsaved changes or changes the document path. Choose an unused `.png` destination on the host.

[Import a still PNG](drawing.md#import-a-png) to edit it as a single layer. Save suggests a new `.sdraw` file and keeps the original PNG intact. Once you save the drawing, Ctrl+S updates that drawing.

On Windows and Linux, type a path or click **Browse**. Choosing a file in the system dialog fills the field. Check the name, then confirm in Draw. Cancel the chooser to keep what you typed. If the Linux chooser is unavailable, enter the path directly. You can work in a second Draw window while the chooser is open.

On Windows and Linux, Draw accepts up to 4,194,304 pixels per drawing, subject to the [image limits](rendering.md#software-implementation). It keeps up to 48 snapshots, fewer for large images. A saved revision stays clean if reached again by Undo. For a new file, choose an unused name. Each save writes and flushes an exclusive temporary sibling first. On failure the previous document remains and the current edit stays dirty. Closing a modified window offers Save, Discard and Cancel.

On Windows and Linux, Open, Save and Export PNG run in the background. Escape cancels a pending Open. Save writes the drawing as it looked when you asked to save. You can keep drawing while it finishes. Newer edits stay marked unsaved. Close waits for the write and asks again if you made more changes. Press Escape to cancel the pending close. SlurbOS opens the initial document at launch. Its [separate writer](guest/README.md#processes-and-file-handles) handles Save, Copy and Export while the editor continues accepting input.

The `*` at the start of the window title and the dot beside the document name mark unsaved edits. Before replacing a file, Draw checks the exact contents against the version it opened or last saved. An external change, deletion or failed comparison opens Save As with a suggested `copy.sdraw` name. Pick an unused destination or press Escape to return to the original window with its edits intact. A successful Save As switches the window to the new file. During close, the window closes only after the copy succeeds or the user explicitly discards the edits. Draw serializes its own replacements of the same file. An independent program that ignores the [save guard](drawing.md#publication-and-png) can still race the final rename.

### Paint with layers

![The Layers panel beside a drawing made of three editable planes](examples/layers.png)

Open [Cove-Layers.sdraw](examples/Cove-Layers.sdraw) and click **Layers** or press **Ctrl+Shift+L**. The top row is the lighthouse. Click its eye to see the coast behind it. Select the sea and click **Add** to insert a transparent layer immediately above the sea. Paint on it, then use **Up** or **Down** to move it relative to the lighthouse. **Rename** accepts accented text. Drag the opacity slider to preview the result on the page. Release to apply it in one undo step. Press Escape during the drag to cancel. Use the arrow keys for single points. Click the percentage to set any whole opacity from 0 to 100, or use the two buttons for five-point steps. **Delete** removes a layer and Ctrl+Z restores it. The last layer cannot be deleted.

The panel docks on the right when space permits. In a narrow window it covers part of the drawing. Press Escape or click outside the panel on the canvas to dismiss it. The wheel over the list changes the selected layer. Hidden and zero-opacity layers ignore brush strokes.

Ordinary opaque drawings keep the original format. Once you edit layers, erasing on that layer reveals what is underneath. The checkerboard shows uncovered pixels. The [layered format](drawing.md#version-2-and-pixel-layers) retains invisible content. PNG combines only the visible layers and preserves transparent pixels. Adding layers to a PPM leads to Save As with a Slurb drawing destination. It cannot overwrite the PPM with a flattened copy.

### Work in half the screen

With a 200% interface on a 1024 × 768 display, one side of a split has about 250 logical units of width. Draw puts its tools above the picture and its zoom controls below. Click the colored brush button or press **B** to change the brush size or color. Pick a swatch or press Esc to return to the drawing. The file menu and Ctrl+S use the same commands as in a wider window.

| Draw at 200% with 100% document zoom | Brush controls |
| --- | --- |
| [![Full-size controls around the pixel canvas](examples/slim-half.png)](examples/slim-half.png) | [![Brush diameter and eight swatches](examples/slim-brush.png)](examples/slim-brush.png) |
| **Layers** | **Rename** |
| [![Layer list in a narrow pane](examples/slim-dock.png)](examples/slim-dock.png) | [![The layer name field and both buttons fit in the pane](examples/slim-rename.png)](examples/slim-rename.png) |

In SlurbOS, select **Open beside** before launching the viewer. The [layer controls](examples/scale-added.png) fit next to the cube. Press **Ctrl+K** to switch focus and use the arrow keys to [rotate it](examples/scale-rotated.png). The viewer fits a pane as small as 200 × 250 logical units. In a narrow native window on Windows or Linux, the graphics selector moves to the lower right.

At the default 18-unit text size, the narrow layout needs at least 236 × 298 logical units. Press **Layers** again or Esc to uncover the picture. Widening the window keeps the same zoom, pixels and undo history.

## Optional scene viewer

Build with `python compiler/driver.py build desktop/viewer --target viewer`. Launch `.\desktop\viewer\build\slurb\viewer.exe` on Windows or `./desktop/viewer/build/slurb/viewer` on Linux. Pass a `.sdraw`, PNG or P6 file to wrap a drawing around the cube. With no argument it uses a pattern drawn in memory. Drag the cube or use the arrow keys. Reset restores the original pose. Clear Render 3D to turn off the scene while the controls stay available.

On Windows and Linux the button next to **Render 3D** shows the active graphics mode. Choose **Automatic**, a named card, **CPU only** or **Retry graphics**. Automatic uses the first card in the system loader's order that passes Slurb's [image checks](rendering.md#software-and-accelerated-providers). The title identifies the selected card. If a card fails, the viewer redraws on the CPU and waits for an explicit retry or a new launch. A missing Vulkan installation leaves software rendering available. The SlurbOS guest uses the CPU.

Run `python compiler/driver.py test desktop/vulkan` to check available adapters. Run `python compiler/driver.py test desktop/viewer` for rendering without a display. The resulting `desktop/viewer/build/slurb/viewer-probe` accepts `--native` for a local window and input test or `--measure` for 25 fixed poses per provider. On Windows append `.exe` to the executable name. Run `python desktop/measure_viewer.py` for a [timing summary](rendering.md#measuring-the-viewer) and pixel comparison. Use `--built --release` for a run that frees the buffers after each pose or `--built --input` to compare turning the cube with moving the menu highlight. Run `python desktop/measure_viewer.py --verify` to recheck the recorded Windows and Linux samples offline. **CPU frame** means the current image exceeds a device limit. The next supported image can still use the card.

To render a single frame without opening a window, give the viewer a second path ending in `.png` or `.ppm`. Use `--sample` as the first argument to render the built-in pattern. The output path is written directly, so use a separate file.

The [scene library](rendering.md#optional-scene-library) has no dependency on the toolkit. Draw, the form and the desktop can be built without the viewer.

## SlurbOS

Boot the [UEFI image](../README.md#run-slurbos) and enter `coffee` for the form and counter, `viewer` for the textured cube or `studio` for a scratch drawing. The [static guest port](guest/README.md) uses the same classes and handlers as the hosts. Use `studio [PAGE [EXPORT [COPY]]]` to give the first window a document, an optional PNG destination and an optional Save As destination. Here is a session with all three.

```text
touch drawing
touch output
touch backup
studio drawing output backup
```

Draw a line, press Ctrl+S to save the document and Ctrl+E to export a PNG. Click Copy and press Enter to save an editable copy. The title changes to `Copy.sdraw`. Subsequent saves go to `backup`. Close with Ctrl+W. Use `studio drawing` and `studio backup` to reopen the original and copy separately.

All three files must be distinct. Both optional destinations must be empty at launch. The names `Drawing.sdraw`, `Drawing.png` and `Copy.sdraw` in the UI label the granted handles. If the original changes before Save, Draw offers the alternate when available. Escape keeps your work in memory. Without an alternate, a stale save fails and leaves the edits in the window. A second window is a scratch drawing and receives no file grants. To keep a PNG import editable from the console, grant an empty Copy destination. The desktop launcher can request the destination when you save.

The application accepts a blank document, a Slurb drawing or a P6 file with up to 349,525 pixels per layer and 1,398,100 across all layers. It keeps up to six revisions per window and opens up to two windows. Each file must fit 1 MiB. Guest saves verify the file revision at publication. Stale writes are refused. Ctrl+K switches windows, Ctrl+U minimizes, Ctrl+R restores and Ctrl+L toggles maximization. Ctrl+C interrupts the session. Files on the RAM filesystem disappear on reboot.

For a shared installation, see [launching Draw with user permissions](permissions.md#try-the-current-implementation). The user can approve a document or a folder, open one file read-only or for editing and revoke that decision. The protected launch currently supplies one file.

### Open apps in one session

Enter `desktop` in SlurbOS. A [system disk](../README.md#boot-from-a-system-disk) opens it by itself after a start. On the first UEFI launch, [choose your keyboard](text.md#choose-a-keyboard-in-slurbos). Try a word and press Enter to apply, or Esc to skip. Later, press K in Apps to change it.

Open an app by clicking its name, pressing its number or using Up, Down and Enter. The UEFI guest offers Draw, the 3D viewer and Coffee with its counter. Ctrl+G then F, E, T, P or A opens [Files, Text, Terminal, Permissions or Tasks](desk/README.md). Use Ctrl+G then N to [review notifications](desk/README.md#review-notifications). Press Ctrl+G then S for [Settings](desk/README.md#adjust-the-desktop), or Ctrl+Shift+R for [captions and keyboard review](reader/README.md). With accounts enabled, use Ctrl+G then L to lock or Q to sign out. The hosted OS offers the smaller drawing app, Tally and the order form. The programs start only when selected.

1. Open Draw. Press Ctrl+G or click **Apps**. The first app keeps its state.
2. Select **Open beside** with Space or a click, then open the viewer. In the hosted OS choose Tally. Leave the box clear to use movable windows. Coffee in the guest opens two windows of its own.
3. In a split, drag the divider. Ctrl+K switches focus, Ctrl+U changes the divider position, and Ctrl+L expands or restores a pane. Ctrl+T returns to movable windows. To split two compatible windows again use Ctrl+T, click **Split**, or drag a title to the left or right edge.
4. Ctrl+W asks the focused app to close. If it accepts, the other app returns to its previous bounds. The desktop stays open even after the last window closes. Press Esc to dismiss the menu, then Esc on the empty desktop or click **Exit desktop** to return to the shell.

| Choose Open beside | Keep both apps visible | Restore movable windows |
| --- | --- | --- |
| [![Apps over Draw](examples/desktop-beside.png)](examples/desktop-beside.png) | [![Draw and the viewer in a split](examples/desktop-turned.png)](examples/desktop-turned.png) | [![The same apps in movable windows](examples/desktop-floating.png)](examples/desktop-floating.png) |

New apps start without documents. In Draw, press Ctrl+S to [choose a name and folder](desk/README.md#save-a-drawing), Ctrl+O to open another drawing or Ctrl+E for PNG. Text uses the same trusted chooser. Opening the viewer next to Draw leaves both programs independent. The live connection requires `workspace preview`.

### Split workspace

`workspace` starts two independent programs, a form and a key counter, in the hosted OS or the guest. In the UEFI guest use `workspace studio` for Draw and a rotatable cube. To save work, create fresh files with `touch page`, `touch output` and `touch copy`, then enter `workspace studio page output copy`. Only Draw receives the file grants. The viewer uses its own texture.

For a [live preview](presentation.md#try-it-with-a-drawing), start `workspace preview`. Click Fit, select a color and press ] a few times to make the brush larger. Draw on the left and release the mouse. The right side shows the same picture on every face of the cube. Drag the cube to turn it. Try Undo and Redo in Draw. Closing Draw leaves the last picture on the cube. Closing the viewer leaves the editor usable.

To save, use `workspace preview page output copy` with the same file setup as above. The viewer sees each finished edit before Save. It receives no file access. Use `workspace studio` for independent work.

Click a pane or its entry in the shared bottom strip to focus it. Drag the divider to resize. Ctrl+U cycles the width choices, Ctrl+K switches focus and Ctrl+L expands or restores the active pane. Ctrl+W requests close. When one app exits, the other fills the work area. Close both to return to the shell. Ctrl+C interrupts the job and can lose unsaved edits.

Each app gets one view in this mode. New is disabled in Draw. File commands move to a second row on a narrow display. Use `studio` for multiple editor windows. The [workspace design](presentation.md#a-slurbos-workspace) explains the prototype limits.

### Small freestanding clients

The hosted OS and UEFI guest both support `windows` for a smaller order form and counter, `windows check` for the multi-window exercise and `draw` for a 160 × 112 scratch page. The small client still uses two distinct files. **Use an expendable second file. Saving overwrites its contents.**

```text
touch page
touch stage
draw page stage
```

Click the drawing window to focus it. A guest page must be empty or a 160 × 112 P6 file in the format written by this client. It keeps 12 snapshots. The app writes the staged revision, truncates leftover bytes and waits for a transactional whole-file copy to `page`. Close the two windows, then type `draw page stage` again to reopen. The counter receives no document handles. Files on the RAM filesystem disappear on reboot.

The smaller drawing client uses P, L, E, H, [ and ], − and +, F to center, Z and Y for history, and S to save. A dirty drawing accepts S to save, D to discard or Escape to cancel.

## Verification

See [the test results and their limits](verification.md) for the recorded runs and package hashes.

From the repository root, replace `python` with `python3` on Linux. The first thirteen commands run without a display. The storage checks use disposable documents. The native, access, presentation and measurement probes require a desktop session.

```text
python compiler/driver.py test desktop/graphics
python compiler/driver.py test desktop/gui
python compiler/driver.py test desktop/keyboard
python desktop/tests.py keyboard
python compiler/driver.py test desktop/apps
python compiler/driver.py test desktop/desk
python compiler/driver.py test desktop/scene
python compiler/driver.py test desktop/viewer
python desktop/tests.py preview
python desktop/tests.py storage
python desktop/tests.py lifetime
python desktop/tests.py panels
python desktop/check_guides.py
python desktop/tests.py native
python desktop/tests.py chooser
python desktop/tests.py input
python desktop/tests.py access
python desktop/tests.py presentation
python desktop/tests.py measure
python build.py --check window_service
python build.py --check split_workspace
python build.py --check drawing
```

The [accessibility test](verification.md#assistive-service-checks) runs on its own or as part of `native`. It uses the Windows system libraries or a private Linux session with `dbus-run-session`, `gdbus`, libatspi, GLib and an AT-SPI registry. The Linux application can run without the optional service.

`chooser` drives Draw on an isolated Windows desktop or a private Linux session bus. On Ubuntu the test needs `dbus-run-session`, `python3-dbus` and `python3-gi`. The Linux test supplies the portal service. See the [picker checks](verification.md#choosing-files).

`preview` builds a lighthouse drawing in Slurb, saves and reopens it, then renders both themes and a conflict prompt with enlarged text at 200% page zoom. The `*-large.ppm` and `*-menu.ppm` frames show 200% interface enlargement with the same page zoom. It wraps a cube with the same drawing loaded from PPM, interlaced PNG and both Slurb formats and compares all four frames. It verifies the [vector illustration](graphics/examples/harbor.slurb), the shared client frames and both minimum-size layouts at normal and enlarged text sizes against reference hashes. Open a copy of `desktop/apps/build/slurb/windows-cove.sdraw` or `linux-cove.sdraw` or the corresponding `*-layers.sdraw` to try it. The corresponding `*-draw.ppm` and `*-contrast.ppm` contain the full client area.

For the standalone vector example run `python compiler/driver.py build desktop/graphics --target harbor`. Run `harbor.exe` or `./harbor` in `desktop/graphics/build/slurb`. It writes `harbor.ppm` and `harbor.png` to its working directory. Both files contain the same pixels.

The [guide checks](check_guides.py) compile and run the Slurb snippets in the toolkit, renderer and drawing guides. They also check that the partial presentation excerpt matches Draw's event loop.

`lifetime` repeats the Draw tests in a single process. It checks that additional windows, drawing previews, icon masks and filename edits leave the live allocation count unchanged. A second run fills released allocations with diagnostic bytes to expose stale references.

`storage` independently checks drawing records and PNG scanlines, forces a publication error, retries and checks two writers saving concurrently. Linux also forces a short write. With a built ISO, `python kernel/tests/boot.py vmware --studio` tests the guest drawing app, `--clients` checks the window-free snapshot, Coffee and the viewer, `--workspace` runs Draw and the viewer side by side and `--preview` checks live updates and closing either side.

Build the hosted OS first for `--check`. The [kernel recipes](../kernel/tests/README.md) cover VMware and the hosted graphical tests. `native` uses two real host windows, exercises independent close decisions and writes a normalized 125% form image in `desktop/apps/build/slurb/`. Compare `windows-coffee.ppm` with `linux-coffee.ppm` byte for byte. `measure` replays 48 moves in a hidden window, checks the final pixels and prints microseconds for full and clipped submission. It measures dispatch through the host drawing call. Measuring actual display time needs a presentation clock.

The [response report](responsiveness.md) follows a pencil stroke through a busy SlurbOS desktop. Run `python kernel/tests/response/results.py kernel/tests/evidence/response` to verify and summarize the recorded trials. The [reproduction guide](../kernel/tests/response/README.md) explains how to make a private timing image and repeat the block-sharing experiment.

## Design and scope

Start with the [decisions](questions.md), [window system](graphics.md), [renderer](rendering.md), [toolkit](toolkit.md) and [remaining work](roadmap.md). Current native text and accessibility support covers the toolkit's own editing, layout and semantic APIs. The platform bridges for full composition and assistive services remain open. The renderer runs on the CPU with project-authored glyphs.
