# Slurb GUI toolkit

The [Gui library](gui) draws controls with [Graphics](graphics) inside each application. SlurbOS, Linux and Windows use the same classes and handlers. The [native window adapters](native) handle the host event loop and present completed pixels. The [SlurbOS adapter](guest/port.slurb) uses the window protocol also used by the [small freestanding programs](../programs/toolkit). See the [decision record](questions.md) and [run guide](README.md).

**T7 · Window-free operation.** A program can process events without loading any GUI libraries. A panel can own controls and paint into an image without any native window or connection. [Programs, panels and presentation](presentation.md) explains ownership, close behavior, the optional native presenter and the SlurbOS workspace.

## From the current form to a reusable library

**T1 · Application code holds objects.** A panel owns its controls. Keep the references that a handler or future layout pass needs. An application can move the Order button or put a label before it without changing which handler runs. A form has no public widget numbers, table indexes or memory offsets.

These excerpts use the actual API from [Coffee](apps/forms.slurb). The button captures the input and status objects. Pressing Enter uses the same default button.

```slurb
let w = Panel("Coffee order");
let name = TextField(w, "Name");
let status = Label(w, "Enter a name to order.");
let order = Button(w, "Order");
order.OnClick(() => {
    if (name.Text().Trim() == "") {
        status.SetText("Please enter a name.");
        name.Focus();
    } else {
        status.SetText(name.Text());
    }
});
w.SetDefaultButton(order);
name.Focus();
```

The [complete form](apps/forms.slurb) also stores a `Choice` and a `CheckBox`. The selected size is read by value with `size.Selected()`. The [startup code](apps/coffee.slurb) adds two `Window` objects to one `Presenter`. Each has its own panel, layout and handlers. Both run through the same presenter on all three systems. [Tests](apps/tests/forms.slurb) create fresh forms and compare keyboard, pointer and semantic actions after reordering.

### Object identity and lifetime

`Panel`, `TextField`, `Button`, `Command` and the other handles are thread-bound, copyable classes. Copying a handle preserves object identity. The [registry](gui/registry.slurb) resolves an opaque identity to live state on the owning thread. `View()` gives a common `Control` for layout, painting and inspection. `Panel.Root()` supplies the parent reference.

Closing a panel releases its children and owned dialogs. Removing a control invalidates its older references even when another control occupies the same position. An activation on a removed button returns false. Operations requiring live state can fail with `GuiError.Closed`. Structural operations check ownership. A reference to a control in a different panel cannot be used to position a sibling or set the default button.

## Layout, painting and appearance

**T4 · Describe relationships.** [Constraints](gui/constraints.slurb) are the ordinary form layout mechanism. Each edge has a signed logical coordinate. For example, place two equally tall buttons side by side, pinned at the lower right. Only the outer dimensions, spacing and button widths are chosen by the form.

```slurb
let mut layout = Constraints(Form);
let accept = Order.View();
let cancel = Cancel.View();
layout.Pin(cancel, Edge.Right, 16);
layout.Pin(cancel, Edge.Bottom, 16);
layout.Height(cancel, theme.MinimumHeight());
layout.Width(cancel, 96);
layout.SameRow(accept, cancel);
layout.Equal(accept, Edge.Right, cancel, Edge.Left, -8);
layout.Width(accept, 96);
layout.Place(Rect(0, 0, width, height));
```

| Operation | Meaning |
| --- | --- |
| `Equal(a, edge, b, other, gap)` | Set the first edge to the second edge plus the signed gap. |
| `AtLeast`, `AtMost` | Bound the same difference from below or above. |
| `Pin` | Inset a child edge from the matching parent edge. |
| `Guide` | Align to a percentage of the parent span plus a logical offset. |
| `Width`, `Height`, `Across`, `Below`, `SameRow` | Express common relationships with the same solver. |
| `SetPriority` | Select the strength of subsequent rules. |
| `PlaceWithReport` | Place the controls and return the number of relaxed relations. |
| `Place` | Fix the parent rectangle, solve all edges and apply the result together. |

**T6 · Priorities.** `SetPriority` sets the strength for subsequent rules. New solvers start at `Priority.Required`. The solver installs all required relations first, then tries `Strong`, `Medium` and `Weak` in that order. At the same strength the earlier declaration wins. An optional equality moves to the closest feasible value. An impossible optional bound relaxes just far enough to fit. Each accepted result constrains the next one. This makes the order deterministic and keeps the layout reversible as space returns.

```slurb
let mut row = Constraints(Form);
let button = Order.View();
row.Pin(button, Edge.Right, 16);
row.Pin(button, Edge.Bottom, 12);
row.Height(button, 32);
row.AtLeast(button, Edge.Left, Form.Root(), Edge.Left, 16);
row.AtLeast(button, Edge.Right, button, Edge.Left, 80);
row.SetPriority(Priority.Medium);
row.Width(button, 112);
let relaxed = row.PlaceWithReport(Rect(0, 0, width, height));
```

At width 140 this button fits at 108 units and `relaxed` is 1. At 144 its preferred width fits and the count returns to 0. Below 112 its required margins and minimum width cannot fit. The call fails and leaves every prior rectangle intact. `Place` uses the same solver and discards the count. Set `Priority.Required` again before adding any further hard requirements.

The [coffee form](apps/forms.slurb) relaxes spacing and the midpoint guide to keep the choice indicator and check box legible. [Draw's toolbar](apps/tools.slurb) measures each caption for its minimum width. At narrow widths the document name takes the place of the app title. `Font.Elide` shortens display text at cluster boundaries. It leaves the original caption and semantic value intact. The [layout snapshots](apps/tests/references.slurb) cover both apps at minimum size with normal and enlarged text. Both sample forms have compact arrangements. When Draw has at least 436 × 320 logical units and too little room for all file actions, **More** presents the same commands. The menu draws above the canvas, handles arrow keys, Enter and Escape and consumes outside clicks so dismissing it cannot start a stroke.

When required relationships cannot fit, show an enlargement message and call `Form.ShowContent(false)`. This cancels capture and composition, withholds the child nodes from the semantic tree and prevents stale actions and input. Close requests still reach the panel. Call `ShowContent(true)` as soon as the form fits again. Each control retains its individual visibility setting.

The solver starts from the parent edges and propagates lower bounds. Equality supplies a bound in both directions. When multiple positions are feasible it chooses the least positions reachable from the parent. Each edge needs a finite lower bound. Inconsistent cycles, constraints moving the fixed parent, invalid rectangles, cross-axis relationships and stale references fail before publishing any rectangle. Use `layout.MinimumSize(width, height)` to put lower bounds on the offered area. These bounds use the current priority. A smaller area fails for a required dimension, while a preferred dimension can give way and contributes one to the relaxed count. A `Grid` helper and explicit `Place` calls remain available for custom layouts.

**T3 and T5 · Size and theme.** The default [theme](gui/paint.slurb) uses 18-unit text, at least 32 units of control height, a six-unit corner radius, dark ink, clear outlines, light surfaces and a restrained teal accent. High contrast uses black, white and yellow in Draw. Spacing comes from the form. Changing the display scale rasterizes the same logical edges for painting and hit testing. Adjacent rectangles exclude their right and bottom edges.

**T14 · Whole interface enlargement.** The [desktop adapter](native/host.slurb) keeps display density and the user’s percentage separate. `ScalePercent(peer)` rounds their product once. A display at 125% with a 150% preference gives 188%, capped at 400% for very dense displays. `SetEnlargement` accepts 100 through 200. Ctrl+Shift+I changes the preference for all windows sharing that desktop. A scale notification contains the combined percentage in `Code`, display percentage in `X` and the preference in `Y`. Invalidate the font, measurement and layout together. Draw defaults to one drawing pixel per screen pixel at 100% zoom. Use **Match tools** to apply the combined scale to the view. The camera transform is also the inverse mapping for pen strokes.

The application paints background and custom content first, then calls `Paint` for standard controls. Custom-painted buttons retain their normal input, focus and semantic behavior. A drawing surface can clip its content independently of the surrounding layout. The [drawing app](apps/client.slurb) uses the same constraint and handler system for tools, swatches, history and zoom.

## Events and application state

**T2 · Direct handlers.** Bind a local action to the control with `OnClick` or share one `Command` between the button, a menu item and a shortcut. The following uses a Save handler supplied by the application.

```slurb
let save = Command(w, "Save");
save.OnExecute(saveDocument);
let button = Button(w, "Save");
button.Use(save);
let mut menu = Menu(w);
let item = menu.Add("Save", save);
save.Enable(false);
```

A handler runs after the registry lock has been released. It can change the form, replace the handler or close the window. The same handler cannot re-enter itself during dispatch. The toolkit restores its ready state even when a callback fails. A disabled command prevents activation through linked controls. `Button.SetText` updates the caption read by `Text()` and the semantic tree. Calling `Use` again binds another command. For example, [Draw](apps/client.slurb) can turn Open into Copy when the guest has a Save As destination. Focus, default and cancel buttons, tab order and pointer capture belong to each panel.

`DrawingArea.OnPointer` delivers a `Sample` through `Current()` with `Begin`, `Drag`, `End` or `Cancel` and window pixel coordinates. Keep the drawing transform in the editor. [Draw](apps/tools.slurb) queues the intent to the owning window and applies it after dispatch. Completion records one changed revision. A canceled preview cannot change the saved image. [Tests](apps/tests/studio.slurb) compare clipped and full board repaints at several zoom factors and scales.

### Example · Closing a modified document

1. The host requests close. `Panel.RequestClose()` invokes `OnClose` once while a decision is pending. The optional presenter detaches a borrowed panel by default. Draw manages its own presentation and decides when to release the panel.
2. [Draw](apps/session.slurb) cancels a drag. A clean window can close. A dirty document opens a [Dialog](apps/prompt.slurb) that blocks its owner and leaves unrelated windows usable.
3. Cancel dismisses the dialog and calls `CancelClose`. Discard closes the requested document. Save keeps the dialog open on error. A conflict can lead to Save As. The window closes only after a successful write or an explicit discard.
4. `Picture.BeginSave` captures a revision and a ticket. `FinishSave` validates the ticket and marks exactly that revision clean on success. An intervening edit remains dirty. A stale completion cannot clear a retry.

### Slurb ownership and scheduling

Export PNG has its own action. Its completion releases the operation slot and leaves the saved revision unchanged. An export failure restores the file name dialog for correction. The [file format](drawing.md) explains which state survives a round trip.

Win64 queues host callbacks for the application event loop. X11 translates incoming events on the owner thread. [Draw's file worker](apps/writer.slurb) receives owned pixels, publication state and a path. The application keeps the window and controls on the event thread. It checks the peer and ticket before applying a result. Closing waits for publication, Escape cancels the close request and newer edits trigger a fresh decision. Idle applications return to a blocking event wait. [Guest writes](guest/writer.slurb) stay on the owner thread because one process scratch buffer serves all its requests.

### Choosing a file

[Port.FileDialog](native/chooser.slurb) describes an Open or Save request. Use a title, a filter label and a starting path, with an empty string for no suggestion. The filter takes bare extensions. Draw uses this for the **Browse** button.

```slurb
let mut request = FileDialog(FileMode.Open, "Open drawing", "Drawings", suggested);
request.Include("sdraw");
request.Include("png");
let job = Browse(peer, request);
```

Keep the parent peer alive and continue dispatching events. [Draw](apps/writer.slurb) collects the result when `job.IsCompleted()` is true. A successful choice supplies a local path. Cancellation returns an empty string. Keep the previous field and allow typing on failure. Each chooser has its own thread so unrelated document workers can continue. The caller still decides when to open or publish a file.

[Windows](native/chooser-windows.slurb) uses the [Common Item Dialog](https://learn.microsoft.com/en-us/windows/win32/shell/common-file-dialog) with the parent window. [Linux](native/chooser-linux.slurb) supplies the X11 parent to the [FileChooser portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.FileChooser.html). It checks the service owner and request path before accepting a response. Cancelling a pending Linux request sends [Close](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Request.html). SlurbOS has its own [trusted picker](desk/README.md#save-a-drawing) which grants access to the selected document.

## Text and editing

The project authors [Slurb Sans](graphics/face.slurb) and the [bitmap recovery face](../programs/toolkit/font.txt) locally. No font or Unicode data download is part of the build. The [text layer](graphics/text.slurb) uses measured advances and common cluster boundaries for drawing, hit testing, caret movement and selection. It preserves the original spelling of supported accented characters and shows a fallback for unsupported glyphs. Check `João`, `ação`, precomposed é and an e followed by U+0301. Neither form should leave a stray accent after Backspace.

Use `field.SetPlaceholder(text)` for a hint in an empty field. Supply a separate accessible label. The hint stays out of the editable value, selection and clipboard.

`InputText` separates composition from committed text. [TextEdit](graphics/edit.slurb) owns selection, composition, cancellation, scrolling, insertion and deletion. A [TextArea](gui/memo.slurb) supports hard line breaks, keyboard movement and pointer selection. Use `SetWrap(true)` on a text area or label to wrap at the available width. A code editor can keep the default horizontal scrolling. See [text and keyboard input](text.md) for line breaks, host behavior, supported characters and checks. Bidirectional runs and general grapheme segmentation remain open.

## Controls and accessibility

The initial set includes labels, check boxes, radio buttons, choices, sliders, buttons, commands, menu items, single-line fields, multiline areas, custom drawing areas and owned dialogs. `Semantics(panel, scale)` returns an in-process [snapshot](gui/input.slurb) with role, name, value, physical bounds, enabled, checked and focused state plus a live action target. `Invoke` follows the normal focus and activation paths. Query a fresh snapshot after a change. A removed node cannot target its replacement.

Use `label.Describe(field.View())` to associate a label and field. A click on the label transfers focus to the control. [Accessibility.Refresh](gui/access.slurb) reports insertions, removals, reordering, changes to the label, name, value, state, focus, selection and bounds. Read an editable range with `TextRange` or `SelectedText`. `SelectText` checks the snapshot spelling, the control's current placement and whether input composition is active.

### Radio groups

Use a [RadioGroup](gui/radio.slurb) to keep every alternative visible. Each option is a RadioButton object. The first is selected at creation. Lay them out with their `View()` references like other controls.

```slurb
let rights = RadioGroup(panel);
let read = rights.Add("Read");
let edit = rights.Add("Edit");
read.OnSelect(() => { status.SetText("View the document"); });
edit.OnSelect(() => { status.SetText("Make changes"); });
```

Tab visits the selected option once per group. Arrow keys move to the next available option and wrap. Space or a click selects the focused option. Only a change invokes the newly selected control's handler. `read.Select()` is silent. `edit.IsSelected()` reads the live choice. The [guest Permissions panel](desk/README.md#give-an-installed-application-access) uses these controls. The host adapters expose the [Windows radio button role](https://learn.microsoft.com/en-us/windows/win32/winauto/object-roles) and [AT-SPI radio button role](https://gnome.pages.gitlab.gnome.org/at-spi2-core/libatspi/enum.Role.html) with checked state.

### Sliders

[Slider](gui/slider.slurb) takes a panel, a spoken name, the inclusive lower and upper bounds and a positive increment. Keep the object in the handler. Here the label shows the value even during a drag.

```slurb
let opacity = Slider(w, "Opacity percent", 0, 100, 1);
let amount = Label(w, "100%");
opacity.Place(Rect(12, 12, 220, 44));
amount.Place(Rect(228, 12, 300, 44));
opacity.SetValue(100);
opacity.OnChange(() => {
    let current = opacity.Value();
    amount.SetText($"{current}%");
});
```

The thumb starts at the minimum. `SetValue` updates it silently and leaves a captured thumb alone. During a drag, read `Original()` for the starting value and `Stage()` for the phase. Preview on `Phase.Begin` and `Phase.Drag`, commit once on `Phase.End` and discard the preview on `Phase.Cancel`. Escape and loss of capture restore the starting value before calling the handler. Arrow keys adjust by the increment, Home and End go to the limits, and each completed keyboard change sends `End`.

Semantic snapshots expose `Number`, `Minimum`, `Maximum` and `Increment`. `SetNumber` rechecks the live object and value before dispatch. Windows exposes a slider with a decimal MSAA value. Linux provides the [AT-SPI Value interface](https://gnome.pages.gitlab.gnome.org/at-spi2-core/devel-docs/doc-org.a11y.atspi.Value.html). Both bridges accept whole values within the range. See [Draw's layer dock](apps/dock.slurb) for a captured control used from a command queue.

### Assistive services

The ordinary [window loop](application/application.slurb), [Draw](apps/session.slurb) and the [viewer](viewer/interactive.slurb) publish the visible panel after painting. Draw publishes its active dialog when one is open. Custom window loops can use `Port.Expose(peer, panel, scale)` after presenting and deliver `Signal.Assist` to `Port.Assist(peer, panel, scale, event)` on the owner thread. The [adapter](native/access.slurb) rechecks the object and presentation before running a handler. Native child numbers and paths expire when the structure changes. Application code continues to use objects.

* The [Windows bridge](native/access-windows.slurb) implements the client area of [IAccessible](https://learn.microsoft.com/en-us/windows/win32/api/oleacc/nn-oleacc-iaccessible) through [WM_GETOBJECT](https://learn.microsoft.com/en-us/windows/win32/winauto/how-to-handle-wm-getobject). A client can read names, values, roles, focus, state and screen bounds, hit-test, focus and invoke. The bridge sends Windows event notifications. It does not implement UI Automation text ranges.
* The [Linux bridge](native/access-linux.slurb) registers with the [AT-SPI registry](https://gnome.pages.gitlab.gnome.org/at-spi2-core/devel-docs/doc-org.a11y.atspi.Socket.html). It provides a cache, [accessible objects](https://gnome.pages.gitlab.gnome.org/at-spi2-core/devel-docs/doc-org.a11y.atspi.Accessible.html), relationships, geometry, actions, [text ranges](https://gnome.pages.gitlab.gnome.org/at-spi2-core/devel-docs/doc-org.a11y.atspi.Text.html), selection and change events. The [dispatcher](native/atspi.slurb) polls X11 and the local [D-Bus connection](https://dbus.freedesktop.org/doc/api/html/group__DBusConnection.html) together. With no usable accessibility bus or `NO_AT_BRIDGE=1`, normal input remains available.
* The [SlurbOS reader](reader/README.md) builds focus and review announcements from the panel tree in each participating application. The [guest adapter](guest/access.slurb) returns a bounded response over the focused window connection. The compositor handles captions and optional host speech. Use `Port.Describe` for the current context and status.

Run `python desktop/tests.py access` in a graphical session. See [verification](verification.md#assistive-service-checks) for the tested paths and limits. [Text and Files](desk/README.md) use the same control classes with a guest file picker and cross-process document drops. Text areas support selection and copying in read-only mode. The host bridges expose that state. Virtualized lists and a general host drag API remain open. A path entered into an application dialog uses the app's existing authority. The [scoped desktop services](permissions.md#user-interaction) provide a file picker for Text in the guest.
