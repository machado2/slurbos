# Graphics and GUI decisions

This is the decision record for [D00](roadmap.md#d00--graphics-input-and-application-toolkit). The [graphics plan](graphics.md) and [toolkit plan](toolkit.md) distinguish the agreed direction from proposals that still need review.

The project already calls for a software rendering path, a usable text console after graphics stops, isolated applications, keyboard navigation, display scaling and an accessibility tree. Keep these requirements in every design.

## Decisions

| ID | Agreed direction | Consequence |
| --- | --- | --- |
| G1 | Build the same Slurb application source for SlurbOS, Linux and Windows. Offer native top-level windows on each target when requested. | Compile for each target's ABI and link its window adapter. Running the hosted SlurbOS desktop remains a separate test mode. |
| G1a | Slurb implements and draws its own standard controls on all three systems. | Share layout, interaction, painting and accessibility semantics. Use platform interfaces for window management, input methods, assistive services and trusted dialogs. |
| G2 | Each app renders its surface contents. The compositor combines finished surfaces and manages windows. | Keep widgets, drawing commands and 3D scenes in the app. Transfer a completed image or surface with its changed area and synchronization information. |
| G3 | Design the public 2D and 3D APIs together from the start. Keep a software desktop. | Define shared image, presentation and resource lifetime rules in the first milestone. A machine with no 3D device can still run the desktop. |
| G3a | Start with meshes, textures, shaders and passes. | Build cameras, materials, lighting and scene management later in an optional library. |
| G4 | Create our own fonts. Do not download Unicode data. | Author glyphs, metrics and the supported character mappings in the project. Preserve unsupported text and show a missing-glyph symbol. |
| G5 | Prioritize smooth software 2D after the guest application port. | Add antialiased curves, affine transforms and gradients that work on the same images as 3D. |
| G6 | Keep full detail while moving a model. Skip outdated positions if rendering falls behind. | Keep the newest requested pose, preserve input order and finish on the exact release position. Saving and exporting always use the complete scene. |
| G7 | Use a graphics card when it passes Slurb's checks. Fall back to software if it stops working. | Check the actual device against reference images before selecting it. Retain the input needed to retry a failed frame on the CPU. Keep the software desktop available throughout. |
| G8 | Stay on the CPU after losing a card until the user chooses Retry or reopens the app. | Retry creates a new device and repeats the image checks. No automatic retry loop runs while the user works. |
| G9 | Follow the system's preferred graphics device. Allow an explicit override. | Consider eligible hardware in the order supplied by the host graphics loader. Check the selected device even after an override. |
| G10 | Prioritize Portuguese and other Latin languages, punctuation, currency and common symbols. | Check the [Slurb Sans sample](examples/slurb-sans.png), the full glyph sheet, accent pairs and keys that produce these characters. |
| T1 | Give windows and controls classes. Application code uses references to the objects. | A form can store a `TextField` or capture a `Button` in a handler. No numeric widget IDs, positions in a control list or internal memory offsets appear in app code. |
| T2 | Attach event handlers directly to controls or commands. | A button can own its click handler. A Save command can share one handler and enabled state between a button, a menu and a shortcut. |
| T3 | Use moderate default sizes and spacing. | Test a typical form and a busy editor at normal and enlarged text sizes. Exact dimensions are theme settings. |
| T4 | Define ordinary forms with constraints between controls. | Refer to another control's edges, pin to the parent, express equalities and bounds, then publish a complete solution. Keep exact drawing coordinates for custom surfaces. |
| T5 | Use light surfaces, clear outlines, a restrained accent and gently rounded controls. | Keep the same relationships under enlarged text and high contrast. |
| T6 | Layout priorities let less important relationships yield under pressure. | Keep required constraints intact, then preserve stronger preferences before weaker ones. |
| T7 | Support all four uses. Programs can work without a display, embed panels in another view, present movable windows or share a SlurbOS workspace. | `Main` controls program lifetime. `Panel` owns controls. Presentation is optional and scoped. A split alone gives neither program access to the other's data. |
| T12 | Use the host keyboard and input method on Linux and Windows. Slurb draws the text. | Keep platform composition inside each adapter. A form sees separate preview, cancellation and committed input. |
| T13 | Offer common keyboard layouts during SlurbOS setup. Include US, US International and Brazilian ABNT2. | Make the current layout visible and let people try typing before they apply their choice. Keep switching available after setup. |
| T14 | Enlarge the interface together. | One scale applies to text, control geometry, icons, spacing and pointer mapping. Document magnification remains separate. |
| D1 | Use a pixel drawing application as the first complete test. | Exercise pencil, line, eraser, pan, zoom, undo and pointer capture through real windows. |
| D2 | Save editable work in an extensible Slurb format and export PNG. | Version the document, preserve annotations and reject unsupported layers. Exporting a flattened copy leaves the original revision and file name alone. |
| D3 | Keep both versions when another window changes the original. | Save offers Save As with a new name. Cancel keeps the edits in memory and the original file stays untouched. |
| D4 | Save exactly the revision selected at the start of Save. | Keep editing while a Windows, Linux or SlurbOS worker writes. Mark only the submitted revision clean and keep any newer edits unsaved. |
| D5 | Add, rename, reorder, hide, delete and set the opacity of pixel layers. | Retain editable layers in Slurb drawings and combine visible pixels on PNG export. |
| D11 | Keep Draw’s path field and add Browse on Windows and Linux. | [The system picker](toolkit.md#choosing-a-file) fills the field. Review or edit the path before confirming. SlurbOS uses its own trusted picker. |
| P4 | Approve a file or a whole folder, with a separate folder confirmation and a Read or Edit choice. | [Permissions](desk/README.md#give-an-installed-application-access) initially selects Read. A folder confirmation names the folder and includes future files below it. |
| A3 | Apps choose a private library or a common SlurbOS provider. The toolkit follows the same rule. | [Palette](installation.md#use-the-system-toolkit-or-ship-a-private-copy) runs with either copy. Windows and Linux packages supply their own Slurb libraries. |
| A4 | Keep access through compatible system toolkit updates. Ask again for app or private library changes. | The loader rechecks the complete graph. Only the toolkit selected through the system search path qualifies. |

## Graphics

See [native windows and controls](graphics.md#native-windows-and-controls) for the distinction between G1 and G1a. The [rendering comparison](graphics.md#what-crosses-the-process-boundary) explains G2 using a model editor. The [target checks](roadmap.md#native-application-checks) separate native apps from the hosted OS.

The [rendering API](rendering.md) describes G3a and the [software path implementation](rendering.md#paths-and-gradients) follows G5. G4 applies to the font sources and the text implementation on every target. Keep the supported character and script ranges explicit.

**G11 is open.** A visible native viewer currently keeps [one bounded set of rendering buffers](rendering.md#reusing-completed-frames). Minimize or hide it to release those buffers. Switching focus while leaving the viewer visible keeps them ready. Other choices include retaining them while minimized or releasing them after each frame.

## Toolkit

See the [coffee order example](toolkit.md#from-the-current-form-to-a-reusable-library) for T1 and T2. Windows, Linux and the statically linked SlurbOS applications use the same object classes and handlers. The small freestanding clients remain available for protocol tests. The [layout plan](toolkit.md#layout-painting-and-appearance) covers the sizing, constraints and theme chosen in T3–T6.

**T7 · Programs and presentation.** The [four uses](presentation.md) are all supported by design. A thumbnail generator needs no window. A color picker can belong to an existing view. A calculator can move freely. A reference picture can sit beside Draw with a shared divider. The choice of a default desktop arrangement remains open.

**T8 · Sharing a drawing.** The [red dot example](presentation.md#try-it-with-a-drawing) compares two independent apps with a live preview. The preview is an opt-in demonstration. No default sharing policy has been selected. An update after Save remains a possible alternative.

**T9–T11 · Provisional behavior.** The [session launcher](README.md#open-apps-in-one-session) opens movable windows by default. Open beside, Ctrl+T or an edge drag places two compatible windows side by side. Closing a side restores the other window's original bounds. The preset workspace commands continue to expand the remaining app. Placement alone shares no data. Automatic changes after a save and the default arrangement are still open for discussion.

**T15–T16 · Open choices.** Host clipboard sharing needs a default policy. For now a narrow Draw window moves file commands to More. A small window may overlay the Layers panel on the page. Both behaviors should keep the keyboard shortcuts available.

**T17 · Page size across monitors, working default.** Draw starts with one document pixel per screen pixel at 100%. Click the zoom percentage or press Z to choose **Match tools** for a view that follows the interface or **Fit page** for a one-time fit. The choice is local to that view. It leaves document pixels and undo history intact. The default is still open.

## First application

**D1 · Drawing application.** Start with a pixel canvas, pencil, line, eraser, pan, zoom and undo. Use it to exercise clipping, pointer capture, undo, object references and direct handlers in a real application. The [first application test](roadmap.md#first-application-test) covers lost capture, editing at several magnifications, durable saves and window close decisions. Keep the general text editor and desktop shell on the later distribution roadmap.

**D2 · Files.** The [drawing format](drawing.md) describes `.sdraw` versions 1 and 2, lossless pixel storage, metadata and forward compatibility. Save and Export PNG have separate publication and error handling.

**D3 · File conflicts.** Preserve both versions. A changed file opens Save As with a new name suggested. Escape keeps the unsaved edits in the window. SlurbOS needs a separate file grant for the copy. [Publication and PNG](drawing.md#publication-and-png) describes the limits of the native comparison and the guest's atomic revision check.

**D4–D5 · Revision and layers.** Both [native](apps/writer.slurb) and [guest](guest/writer.slurb) writers encode a snapshot of the submitted edit. Undoing a later edit back to that saved state clears the dirty marker. The [Layers panel](README.md#paint-with-layers) changes the editable stack. A PNG records the visible result.

**D6–D7 · Working defaults.** Simple pages use white paper. Erasing in a layered drawing reveals the layers below it and any remaining transparency shows a checkerboard. A PNG can preserve that transparency. Layers opens on the right and can be hidden. These choices can be revisited independently of the file format.

**D8 · First save in SlurbOS, working default.** Open [a folder and filename chooser](desk/README.md#save-a-drawing) with **Home / Drawings** suggested. Wait for confirmation before creating anything. Save the revision requested when the user pressed Save, even if the chooser stays open while they edit. This choice is still open.

**D9 · Layer opacity, working default.** Show the result on the page while dragging. Release to record one edit. Escape or switching away restores the starting amount. The percentage also accepts a typed value. This interaction is provisional.

**D10 · Saving a PNG import, working default.** Import a still PNG as one pixel layer. Save creates a Slurb drawing. Export proposes a separate PNG name. Both operations preserve the source PNG. Replacing the source is an open product decision.

**P1–P3 · Working defaults.** The [local account prototype](permissions.md#saved-accounts-and-approvals) uses opt-in sign-in codes. Accounts and approvals on a disk survive lock, logout and restart until the user revokes them. Logout only ends running access. A different machine, a changed program or a replaced file needs a new decision. Revocation stops further access through the revoked handle. A request already accepted by the storage queue may finish. Code recovery and the sign-in process for an installed system are open decisions.

**P4 · File and folder permissions.** [Choose Read or Edit](desk/README.md#give-an-installed-application-access) before the final review. Opening a folder is distinct from granting access to it.

**S1–S3 · Working defaults.** [Files](desk/README.md#work-with-files) opens a document in an editable tab with Read only and New window choices. Each grant ends with its tab. [Tasks](desk/README.md#recover-a-stalled-app) first requests a normal close. After about three seconds it offers a separate warning and confirmation for a forced stop. Esc cancels the warning.

**S4–S5 · Working defaults.** [Terminal](desk/README.md#use-terminal) continues the signed-in user's folder, history and Slurb variables. [Recovery](desk/README.md#recover-unsaved-text) offers a preview for named documents. Saving the original still requires an explicit choice.

**S6–S8 · Working defaults.** [Settings](desk/README.md#adjust-the-desktop) separates personal choices from an operator-controlled sign-in profile. The [reader](reader/README.md) starts off. Turning it on with the keyboard announces completed words, controls and errors. A user can choose character feedback or controls alone. A host voice over COM2 requires a separate prompt each session and after unlocking. These defaults are provisional.

**S9 · Working default.** [Notifications](desk/README.md#review-notifications) keep routine results in a session list. Problems can briefly appear above the panel. Do not disturb suppresses banners while retaining the unread indicator. The reader can review the list without an interrupting banner.

## Performance

**M1 · Open choice.** While drawing during a one-minute build, the provisional limit is three extra seconds. The [first measurements](responsiveness.md#why-the-scheduler-stayed-unchanged) exceed this limit on one CPU. The production scheduler keeps its existing policy.
