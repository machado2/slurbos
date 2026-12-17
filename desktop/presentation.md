# Programs, panels and presentation

Imagine making thumbnails for a folder of 100 pictures. The program can write all 100 files without opening a single window, even a hidden one. Try `run snapshot` in SlurbOS for a working example of a program that draws a form in memory and encodes a PNG without using the screen.

When you want to paint, you do need to see the page. You can move Draw around in its own window or let SlurbOS give it one side of the screen. We call that side-by-side arrangement a **workspace**. Drag one divider to give either side more room. The programs share a screen. Sharing the picture is a separate choice.

## Try it with a drawing

In both pictures I drew the same three red dots on the left and turned the cube on the right. Look at the front face of the cube.

| Side by side | Live preview |
| --- | --- |
| ![Draw shows three red dots. The cube keeps its five colored dots.](examples/independent.png) | ![Draw shows the same three red dots. They appear on the cube too.](examples/workspace.png) |
| The cube keeps its own pattern. I can use it as a reference while I draw. | The cube shows my drawing. I can check how it looks on the object as I paint. |

[Watch the 41-second demonstration](examples/workspace.mp4) to see a dot appear and disappear with Undo. The recording shows SlurbOS running in VMware. A separate Slurb program drew the captions below the screen using Slurb Sans.

### Try the three ways to draw

* Start `studio` to draw in a movable window. You can move it aside, make it smaller or work on another drawing. A movable window is helpful for a calculator you use occasionally.
* Start `workspace studio` to see Draw on the left and a rotating cube on the right. The two programs stay visible together. Drawing a dot changes only the page. This arrangement is useful when following a reference picture or reading instructions while you work.
* Start `workspace preview` for the same arrangement with a live connection. Click Fit, choose the red swatch and press ] several times to enlarge the brush. Click in the middle of the white page. The dot appears on the cube when you release the button. Turn the cube, then click Undo in Draw. The dot disappears on both sides and the cube stays turned.

Use these commands separately in a [SlurbOS guest](README.md#slurbos). The divider adjusts the space each program gets. Ctrl+L fills the screen with the current program and brings the other pane back on the next press. Ctrl+W asks to close the focused program. A drawing opened without a file is temporary.

Screen arrangement and sharing are separate choices. Only the explicit preview command sends an image. A preview that updates after Save would suit publishing a finished page while keeping experiments private. The current example updates after each completed edit, including unsaved ones.

A background job needs none of this. For example, a thumbnail generator can read a picture and write a small copy while the screen is off. A palette inside Draw is different again. It is part of Draw, so the operating system has no reason to manage it separately.

## Choosing what to build

| Task | What the program needs | Who arranges the screen |
| --- | --- | --- |
| Index files overnight or wait for a build request | `Main`, a source of events and a way to report results | Nobody. A worker can run when nobody is signed in. |
| Export a drawing or generate thumbnails | An `Image` and the rendering code | Nobody. Store the result or return it to the caller. |
| Test a form, print a preview or embed a color picker | A `Panel` with its controls and handlers | A test, image renderer or parent view supplies the bounds. |
| Edit several documents, move a palette to a second display or compare overlapping views | Panels presented in separate windows | The user and the platform window manager choose positions. |
| Keep a canvas and an independent preview visible together | One submitted surface per client in a SlurbOS workspace | The compositor partitions the display. The user moves the divider or expands either side. |

A single app can draw several panels in its own surface. This is the simplest way to keep a toolbar near its canvas. An OS workspace earns its extra complexity when the participants are separate programs with distinct data, failure and permission boundaries. Examples include an editor with a running preview, a build log beside a test runner, or a kiosk with a separate operator view. A fixed split consumes room even while a companion is idle. A movable palette is often better on a large display. A worker that occasionally reports progress may need neither.

## Program lifetime

`Main` controls the lifetime of the examples. The [event worker](examples/events/worker.slurb) starts a producer, receives a pipe message after a timer fires and joins the task. The runtime supplies the scheduler. The worker has no application object, display connection, hidden native window or graphics dependency.

[Graphics](rendering.md) operates on memory images. It does not open the GUI or the display adapter to draw a path, render a mesh or encode a PNG. The [off-screen form](examples/offscreen/snapshot.slurb) adds controls, sends Enter to a focused field and saves the result. Its package imports only the graphics and GUI packages. SlurbOS runs the same form with `run snapshot` in an ordinary shell job. See [the guest example](guest/README.md#a-form-without-a-window) for saving to a granted file.

Closing the last presentation returns control to the caller. The [interactive example](examples/show.slurb) optionally saves the same panel after the window closes. An ordinary program can return immediately. A program with work to finish can wait for it, write its result or present another panel. Work that must survive a process exit belongs to a separately managed service. Closing a window cannot turn a process into a service.

## One form, several uses

[GreetingForm](examples/greeting.slurb) creates a `Panel`, a text field, a button and a label. The button holds a handler that reads the field and updates the label. No part of that module chooses a display. Build the same source with a different entry point for an off-screen rendering or a native window.

* For two or more embedded panels, use an [Embedding.PanelGroup](gui/embedding.slurb). It accepts nonoverlapping rectangles, routes the input stream and clips the panels to a shared image. The [paired example](examples/offscreen/paired.slurb) renders two forms in one process without a display.
* For a snapshot, paint into a separate canvas. The result is independent pixel data. A later layout pass changes the live control positions, so a snapshot at another size must restore the interactive layout before input resumes.
* For a simple native form, call `Windowing.ShowWindow(form.Body, form.Layout(), 360, 100)`. The [optional presenter](application/application.slurb) handles platform events, layout, painting, scale changes and close requests. A custom editor can handle events directly through [Port.Desktop](native/host.slurb).

`Gui.Panel` owns the controls, focus, capture, default and cancel buttons, shortcuts and modal children. It has a semantic role of its own. `Panel.Close()` ends that ownership and invalidates references. A [dialog](gui/extra.slurb) is a modal child panel, as in [Draw's Save As prompt](apps/prompt.slurb). The parent keeps drawing while the dialog receives input.

`Gui.Placement` borrows one panel for interactive use. A `Windowing.Window` combines a placement with layout rules and an initial size. Only the adapter creates a platform resource. Closing the window releases the placement, cancels capture and preserves the panel's controls and values. A second simultaneous placement of the same panel is rejected. An old window cannot detach a newer placement. Independent snapshots are always possible.

`Windowing.Presenter` can queue several panels with `Add` and present them together with `Present`. Use `views.Add(form.Body, form.Layout(), 360, 100)` or pass an explicit object with `views.Add(Window(form.Body, form.Layout(), 360, 100))`. The presenter owns the queued window until it closes or the presenter leaves scope. It opens a display connection only if a live presentation remains. Detaching a queued panel revokes that request, even if the panel later acquires a different window. A native close request goes to `Panel.OnClose` if installed. The handler can cancel, detach the presentation or close the panel permanently. With no handler the borrowed presentation detaches. The caller closes each panel when finished. If a handler fails, cleanup releases the borrowed placement without calling user code during stack unwinding.

The first presenter waits for display events on its calling thread. It does not yet multiplex a pipe with window events. Keep independent long-running work on a worker thread or in another process. The [Coffee startup](apps/coffee.slurb) uses this presenter on Windows, Linux and SlurbOS. `Window.OnBackground` draws a divider after layout and before the controls. `Window.OnText` lets the counter respond to committed text after the focused control has processed it. For custom viewports, Draw and the viewer use their own event loops on all three systems.

## Sharing one image inside a program

Add each panel with `group.Add(form.Body, form.Layout(), area)`. The rectangle is in the parent's logical coordinates. It stays assigned to the panel until removal. To resize or rearrange a group, remove the affected panels first and add them back with their new constraints and areas. A placement keeps a control's focus and value across removal. Leave enough room for each panel's required relationships. An overlap, duplicate placement or impossible layout leaves the previous bounds and any ongoing gesture intact.

* `group.Paint` draws into the caller's canvas. The caller controls its background. Independent panel clips include focus rings and respect an existing clip on that canvas.
* `SendPointer` takes pixel coordinates in the shared image and the current button state. A press chooses a single panel through release, even if the pointer crosses into a neighbour. Removing the original panel cancels its drag. A new press must begin before another panel can capture. Call `Cancel` if the parent loses input.
* `Focus` accepts a panel object. `SendKey` moves Tab and Shift+Tab across the complete group in placement order. `SendText` delivers text to the focused panel. Switching panels keeps the previous text and local focus but cancels uncommitted input.
* `Describe` returns one set of semantic nodes with clipped bounds and one active focus. Use `group.Invoke(node)` to move focus and perform an action. An old action cannot reach a later placement of the same panel.

Both forms share an address space. Their handlers can exchange values directly. The parent is responsible for timely processing. A blocked handler can delay the entire group.

## A SlurbOS workspace

The [desktop session](README.md#open-apps-in-one-session) can place two running windows side by side. The launcher starts with movable windows. Select **Open beside** for a second app or use Ctrl+T with two compatible windows. Dragging a title to an edge selects the side for that window. The [layout code](../programs/compositor/layout.slurb) saves the previous bounds with each window's generation. Switching back, closing one side or losing one program restores the surviving windows. A third view returns the session to movable windows. No program has to restart.

The [preset workspace commands](../programs/compositor/workspace.slurb) open a pair directly. `workspace` runs a small coffee-order program and a separate counter. `workspace studio` runs Draw and the 3D viewer in the UEFI guest. The existing `windows`, `studio`, `coffee` and `viewer` commands keep their movable windows. Try the [run guide](README.md#split-workspace).

The two programs in a preset receive distinct drawing buffers and event channels. Neither can draw in the other pane or the system strip. The compositor reserves a 32-pixel strip, supplies the visible boundaries, and accepts one surface per connection. A client can inspect `Desktop.ViewLimit()` before offering more views. This limit belongs to the preset session. It places no limit on off-screen panels or images.

* The focused app has a teal outline. Selecting a tab or clicking inside a pane changes focus without exchanging positions. A pointer press inside a client belongs to that client through release or cancellation.
* The divider belongs to SlurbOS. During a drag it clips the last completed images. Releasing it sends the new sizes with fresh serials. The [surface protocol](graphics.md#protocol-1-in-slurbos) checks submissions and retains the previous image until each app supplies a complete replacement.
* Expand fills the work area with the focused view. The other process retains its state. Switch can change which one is expanded. Restore uses the previous split.
* Close is a request. Draw can ask about edits or refuse to close. With a preset workspace, when a process exits or fails, the surviving app receives the work area. Closing both returns to the shell.

The display is 1024 × 768. Layouts last for the session. In `workspace studio` the viewer uses its built-in pattern. [Live preview](guest/README.md#live-preview) adds an explicit read-only transfer with `workspace preview`. In both cases Draw alone gets the requested files.

## Checks

`python desktop/tests.py panels` removes display variables, inspects the binaries for platform display dependencies, checks a timer and pipe, and compares the active half of a paired PNG with a standalone rendering. `python desktop/tests.py presentation` types into a real form, activates the default button with Enter, closes the view and compares the resulting PNG with the off-screen bytes. The [two-window test](examples/tests/placements.slurb) checks that a handler can update a second panel, detach both presentations and use the edited panel again. The [control tests](gui/tests/controls.slurb) cover exclusive placement, cancellation, stale references and reattachment.

`python build.py --check split_workspace` compares the compositor's output with independently rendered frames and checks focus, divider movement, keyboard controls, a crashed client and page counts. `python kernel/tests/boot.py vmware --workspace` exercises both class-based apps in the guest. Add `--preview` in place of `--workspace` to test an unsaved texture, undo, redo, rotation and either close order. Use `python3` on Linux.
