# Public 2D and 3D graphics APIs

**Decision G3.** Design the two interfaces together from the first [D00 milestone](roadmap.md#d00--graphics-input-and-application-toolkit). The desktop must work in software. An editor should be able to display a 3D model, draw a 2D selection over it and use ordinary Slurb controls in the same window.

**Decision G3a.** Start with a public rendering API. A program supplies geometry, textures, shaders and drawing passes. Place cameras, materials and later lighting in a separate optional scene library. The software implementation uses Slurb closures as the shader stages. A native Vulkan provider can accelerate the [portable drawing subset](#software-and-accelerated-providers). General Slurb shader compilation for GPUs remains open.

## Software implementation

The [Graphics package](graphics) builds a shared library with no display dependency. The guest also links the same implementation into its application images. File paths in the examples use the native host runtime. Later sections describe the provider-independent design and further work.

| Source | Current behavior |
| --- | --- |
| [Canvas and Image](graphics/canvas.slurb) | `Image(width, height, stride)` holds premultiplied `0xAARRGGBB` pixels. Stride counts words. Width and height are positive, stride is at least width, height and stride are at most 16,384, and storage is at most 16,777,216 pixels. A `Canvas` owns its target. `View()` borrows it. |
| [Software 2D](graphics/canvas.slurb) | `Save`, `Clip`, `Restore`, `Clear`, `Fill`, `Outline`, `Rounded`, `Plot`, `Line` and nearest-neighbor `DrawImage` operate on physical pixels. Nested clips intersect. `Damage` accumulates a bounding rectangle until `Acknowledge`. `Clear` replaces. Drawing uses source-over in stored 8-bit channels. |
| [Scale and text](graphics/text.slurb) | Use `Scale` to round shared edges once at 25–800%. `Font` draws [Slurb Sans](graphics/face.slurb) at 6–256 pixels using cached coverage masks. `TextLine` measures and hit-tests supported clusters. [TextEdit](graphics/edit.slurb) owns selection and composition. |
| [Vector paths](#paths-and-gradients) | Fill and stroke lines and Bézier curves using solid, linear or radial paint with an affine transform. |
| [Image files](drawing.md) | `ReadSdraw` and `Sdraw` retain drawing annotations. `ReadRaster` accepts Slurb or P6 pixels. `Png` and `PngAlpha` export RGB and RGBA. The drawing app owns staging and replacement. |
| [Software 3D](graphics/software.slurb) | `Mesh.Add(Vertex)` and `Triangle` define indexed triangles with homogeneous positions and UVs. A borrowed `Image` is the texture. `Pipeline` controls back-face culling, depth testing and writes. `RenderPass` binds a viewport, scissor, stages and optional clears. |

A vertex shader is a Slurb function or closure from `Vertex` to `Vertex`. A fragment shader receives the pixel coordinates, depth, perspective-correct UV and nearest clamp-to-edge sample through `Fragment`. It returns a premultiplied color. The rasterizer clips before perspective division, uses a top-left coverage rule and tests normalized depth against a separate `DepthBuffer`. The [viewport tests](graphics/tests/viewport.slurb) cover half-transparent shared edges, clipping, programmable stages and failure after a partial draw.

```slurb
let mut device = SoftwareDevice(true);
let mut canvas = Canvas(Image(640, 480, 640));
let mut depth = DepthBuffer(640, 480);
let area = Rect(0, 0, 640, 480);
let state = Pipeline(false, true, true);
let mut pass = RenderPass(area, area, state, (p) => p, (f) => f.Sample);
pass.ClearColor = true;
pass.Background = Rgba(247, 248, 250, 255);
pass.ClearDepth = true;
let sequence = device.Submit(ref canvas, ref depth, mesh, texture, pass);
canvas.Outline(area, Rgba(12, 102, 96, 255));
```

The caller supplies `mesh` and `texture`. `DrawIndexed` is the shortcut for identity stages. `Submit` works on private copies, checks the destination, then publishes the two attachments only on success. The returned sequence is already complete. Failure preserves the attachments, pending damage and completion counter. `SoftwareDevice(false)` or `Disconnect()` disables 3D. Existing images and 2D operations keep working. This provider has no GPU command queue or asynchronous display timing.

## Paths and gradients

**G5.** A reusable [Path](graphics/path.slurb) stores contours in local coordinates. Begin each one with `MoveTo` and add `LineTo`, `QuadraticTo` or `CubicTo` commands. `Close` closes the contour. `Box`, `RoundedBox` and `Ellipse` add complete contours. [Draw’s tool icons](apps/symbols.slurb) use the same renderer. Filling implicitly closes open contours. A stroke uses the explicit geometry and a positive width. `Stroke` uses round caps and joins. `StrokeWith` takes a `Pen` for other styles. Integer `Canvas.Line` remains available for pixel art.

The following example draws a rotated badge with a hole. The [harbor example](graphics/examples/harbor.slurb) includes the complete imports and buildable program. With the current compiler, import `Graphics.Affine` along with `Graphics.Canvas` and `Graphics.Spread` with `Graphics.Brush`. A path also needs `Graphics.Knot`, `Graphics.Pen`, `Graphics.LineCap`, `Graphics.LineJoin`, `Graphics.FillRule`, `Graphics.Sampling` and `Graphics.CoverageMask` in scope.

```slurb
let mut badge = Path();
badge.Box(0.0, 0.0, 88.0, 42.0);
badge.Ellipse(22.0, 21.0, 10.0, 10.0);
let map = Affine().Rotate(0.2).Shift(64.0, 48.0);
let a = Rgba(17, 69, 84, 255);
let b = Rgba(52, 172, 147, 255);
let mut ink = LinearGradient(0.0, 0.0, 88.0, 0.0, a, b);
ink.Stop(0.65, Rgba(25, 132, 141, 255));
canvas.Save();
canvas.Concat(map);
badge.Fill(ref canvas, in ink, Affine(), FillRule.EvenOdd);
let edge = Brush(a);
let pen = Pen(1.5, LineCap.Butt, LineJoin.Miter, 4.0);
badge.StrokeWith(ref canvas, in edge, Affine(), pen);
canvas.Restore();
```

[Affine](graphics/affine.slurb) starts as the identity. `Shift`, `Stretch`, `Rotate`, `Shear` and `Then` return new maps and act in reading order. Radians increase clockwise on a screen with y down. The transform carries the outline, pen and paint together. Use `Inverse`, `X` and `Y` to map pointer coordinates back.

`Canvas.Save` and `Restore` scope the rectangular clip and transform together. `SetTransform` replaces the current frame. `Concat(local)` places a group in the current frame using `local.Then(canvas.Transform())`. A path or transformed image applies its own map first, then the group transform. A singular transform is refused without changing the current frame. Clips and all pixel operations, including `Plot`, `Fill`, `Line` and `DrawImage`, continue to take device pixels.

A `Pen` specifies width, end cap, join and miter limit. Butt caps stop at the endpoint, square caps extend by half the stroke width and round caps add a semicircle. A bevel joins the two outer offsets directly. A miter extends them to their intersection, switching to a bevel when the distance to the corner exceeds the limit times the pen radius. A round join uses the swept pen. Closed paths join the last segment to the first and ignore the end cap. A point drawn as a zero-length open segment makes a dot only with round caps.

`StrokeDashed` adds a repeating sequence of painted lengths and gaps. A positive phase skips ahead. A negative phase wraps backward. Each contour restarts at that phase. An odd-length list is repeated twice to restore the initial paint state. Lengths follow the flattened path in local coordinates before the transform stretches the stroke. A dash crossing the start of a closed contour gets one join. Caps appear where paint actually ends. Supply 1–256 lengths from 0.000001 to 1,000,000 and a finite phase within ±1,000,000. The edge budget also limits very dense patterns.

```slurb
let outline = Pen(2.0, LineCap.Round, LineJoin.Round, 4.0);
badge.StrokeDashed(ref canvas, in edge, map, outline, [6.0, 3.0], -1.0);
```

[Brush](graphics/gradient.slurb) creates a solid paint. `LinearGradient` takes two points and endpoint colors. `RadialGradient` takes a center, a positive radius and two colors. Add up to 256 strictly increasing interior stops. Sampling interpolates premultiplied channels and rounds to the nearest 8-bit value. The default `Spread.Pad` extends the endpoint colors. Use `ink.SetSpread(Spread.Repeat)` for a repeating ramp or `Spread.Reflect` to reverse it on alternating intervals. Repeat starts over at an exact multiple of the period. Reflect keeps the far endpoint at each odd multiple. The rasterizer samples a gradient at the inverse-mapped pixel center.

The [scan converter](graphics/scan.slurb) flattens curves adaptively with a one-eighth device pixel bound on chord error. It intersects half-open edges with 16 horizontal sample lines per pixel row. Each line contributes covered intervals on a 1/256-pixel x grid. `NonZero` fills a region when the signed crossing count is nonzero. `EvenOdd` fills it when the count is odd. The union of stroke pieces contributes a single source-over operation per pixel. Crossing the same translucent stroke twice in one call leaves the intersection at the stroke's original opacity. Separate calls composite in sequence.

Coordinates and mapped control points must be finite and within ±1,000,000. A transform with absolute determinant at or below 10⁻¹² cannot be inverted. Preflight limits include 32,768 commands, 16 subdivision levels, 262,144 emitted edges, 131,072 nonhorizontal edges intersecting the vertical clip and 4,194,304 edge-row visits. A geometry or complexity error occurs before any pixel is blended. The [tests](graphics/tests/paths.slurb) cover inverse transforms, stops, fractional coverage, both fill rules, clipping, overdraw and failure. The [stroke tests](graphics/tests/strokes.slurb) cover caps, sharp turns, miter limits, winding, degenerate segments, dash phases, joins at closed seams and rejection of a pattern that would exhaust the edge budget. The mask tests compare both the destination pixels and the amount covered at fractional edges.

### Reusing path geometry

`path.Flatten(device)` returns a new path containing moves, straight segments and explicit closures. The `device` transform sets the subdivision tolerance. The coordinates stay in the original local units. For example, use `path.Flatten(map.Then(canvas.Transform()))` to match a direct draw at today's scale. A later pan or rotation preserves the error bound. Flatten the original again for a larger magnification.

Use this when repeating a fill and a dashed outline with different brushes. An open contour stays open for stroking. Changes to either path leave the other one intact. The returned path has the same 32,768-command limit as a hand-built one. For repeated painting at fixed scale and whole-pixel offsets, a mask also saves the scan conversion step.

### Reusing an icon

`FillMask` and `StrokeMask` save [coverage](graphics/scan.slurb) for a fixed scale. The same shape can have different colors at each position. For example, reuse the badge above for two actions.

```slurb
let tile = badge.FillMask(88, 42, Affine(), FillRule.EvenOdd);
tile.Paint(ref canvas, 240, 20, in ink);
tile.Paint(ref canvas, 340, 20, in edge);
```

A `CoverageMask` owns its samples and transform. Editing the path later leaves the mask intact. `Weight(x, y)` returns 0 to 4096 or zero outside the mask. Use a threshold for pointer hit testing. `Paint` takes a device-pixel origin and obeys the canvas clip. The mask's own transform determines how the brush is sampled. Supply a `Pen` to `StrokeMask` and optionally a dash vector and phase. Rebuild when the shape or scale changes.

A mask packs four 16-bit samples per 64-bit word, including across row boundaries. Only the final word can have unused lanes. The limit is 4,194,304 pixels with each edge at most 16,384 pixels. The direct renderer streams one row at a time and avoids storing the whole shape. [Draw](apps/symbols.slurb) keeps seven small masks for its tools, palette selection and badge. Each window replaces them together on a display scale change.

[DrawTransformed](graphics/sampler.slurb) borrows a source image and maps its pixel edges through an affine matrix. `Sampling.Nearest` keeps the selected texel. `Sampling.Bilinear` blends four adjacent premultiplied samples at the inverse-mapped pixel center. The border samples extend to the antialiased outline. Integral rectangular copies and pixel-art zoom can still use the faster `Canvas.DrawImage`.

```slurb
let pose = Affine().Shift(-32.0, -32.0).Rotate(0.25).Shift(160.0, 120.0);
DrawTransformed(ref canvas, in image, pose, Sampling.Bilinear);
```

### Drawing an image inside a path

`FillImage` samples an image through the shape in one pass. `PaintImage` reuses a mask. Both borrow the source during the call. The `fromImage` transform maps image pixel edges into the original path coordinates. Outside the image bounds the sampler repeats the closest edge pixel. The path supplies the antialiased outline. This example places a 64 × 64 image in the 88 × 42 badge above.

```slurb
let shape = badge.Flatten(Affine());
let fromImage = Affine().Stretch(1.375, 0.65625);
let place = Affine().Shift(20.0, 180.0);
shape.FillImage(ref canvas, in image, place, FillRule.EvenOdd, fromImage, Sampling.Bilinear);
tile.PaintImage(ref canvas, 20, 245, in image, fromImage, Sampling.Bilinear);
```

## Optional scene library

[Scene](scene) layers named models, affine transforms, cameras and materials on top of the public mesh, texture, shader and pass APIs. The [transform module](scene/transform.slurb) composes operations in reading order. `Transform().Stretch(...).Turn(...).Shift(...)` scales, rotates by a quaternion and then translates. A camera uses a world-to-view transform and looks down negative Z, with positive Y up. The perspective focal length is in half-heights. Near maps to zero depth, far to one.

[World](scene/world.slurb) owns its models. Each model has an indexed shape, texture, pose and simple tint material. `World.SetTexture(name, image)` replaces a model’s texture while preserving its mesh, material and pose. The [guest viewer](guest/viewer.slurb) uses this to keep the cube turned while the user paints. Paint uses one shared depth image across the models and one private color target. A failed pass leaves the previous window frame intact. The first library is intended for opaque geometry. A translucent scene would also need ordering and depth-write policies.

The [viewer](viewer) maps an original 2D image onto a six-sided mesh, paints two ordinary GUI controls over the viewport and supports dragging or keyboard rotation. Its [overlay test](viewer/test.slurb) exercises hit testing, cancel, reset and disabling and re-enabling 3D. [Scene tests](scene/tests/models.slurb) check transform composition, occlusion, clipping, invalid inputs and preservation of the last completed image.

## Common contracts

The [device API](graphics/device.slurb) and [selection policy](graphics/selection.slurb) work without a window. The same batch can be rendered on both providers. For example, the following records the triangle from the first example on a padded image. After recording, changing the original texture leaves the frame intact.

```slurb
let target = ImageSpec(96, 64, 100, PixelFormat.Argb32);
let mut batch = RenderBatch(target, Rgba(245, 247, 249, 255));
let mut options = DrawOptions(target.Bounds(), texture.Bounds(), state);
options.Filter = Sampling.Bilinear;
batch.Draw(mesh.Clone(), texture.Clone(), options);
let finished = RenderFrame(ref device, batch);
```

| Object | Role |
| --- | --- |
| `ImageSpec` | Declares size, row stride in pixels and format. `Bytes()` includes padding. `Describe(image)` returns the ARGB layout. Depth stays separate. |
| `RenderDevice` | `Capabilities()` returns a `DeviceInfo` with formats, limits, filtering, provider and availability. Check `Supports` with the intended use. `RenderFrame` checks compatibility and the returned layout. |
| `DrawOptions` | Selects a viewport, scissor, texture rectangle, filter, opaque tint and depth and cull state. Both filters clamp to the chosen texels. Bilinear filtering interpolates premultiplied values. |
| `RenderBatch` | Owns geometry, textures and render state for up to 256 draws and 64 MiB of input. The clear and draws share private color and depth targets. A result is a complete CPU-readable canvas including any required readback. |
| `Renderer<D>` | Tests a candidate against the CPU and retains the tested device. `Render` replays a failed batch in software. `TryAccelerate` lets a caller choose where to run the fallback. `Retry` accepts a fresh device and repeats the checks. |

`InputBytes()` counts six doubles per stored vertex, four bytes per index and the source pixel layouts. `AttachmentBytes(info)` adds the logical color and depth allocations. These are payload sizes. Slurb vector storage, driver padding, command buffers, staging allocations and allocator overhead are additional costs. The color format is premultiplied ARGB8 in the canvas's encoded color space. Software uses 64-bit depth and the current Vulkan implementation uses 32-bit floating-point depth. A declared format alone gives no guarantee of device support.

### Full-detail interactive frames

The [viewer](viewer/worker.slurb) uses `World.Record` to capture a pose, its projection and its textures. A local task drives the optional device. Its fence can yield to input on the same native thread. The CPU fallback runs on an executor worker with the owned batch. Arbitrary Slurb shader closures may capture thread-bound state and stay on the synchronous `Submit` path. Only the UI thread handles controls, presentation or a window title.

There is at most one active job and one pending request. The latter stores the latest revision of the interactive state. It allocates no geometry. Pointer capture, motion, release, cancellation and keyboard events are processed in order. Under continuous movement the most recent complete, compatible frame can be shown. A release, resize, lost capture or command invalidates the earlier result even if the dimensions match. A stopped drag therefore ends at exactly the requested pose. The single-threaded SlurbOS viewer drains up to 64 queued events before each synchronous redraw. It can skip motion already waiting when the frame begins.

The UI waits on input without polling when idle. While rendering, `IsCompleted()` lets it run the next group of events, then yield briefly. `wait` still collects every local job, even on an input error. Render completion, reuse of a submitted window buffer and physical display timing are different events. [The window protocol](graphics.md#window-protocol) governs release and presentation.

## Public 2D interface

Use `Canvas` for a scoped sequence of drawing operations on an image or frame. The target interface also includes future work such as group opacity. See the [software implementation](#software-implementation) for the supported subset.

| Group | Operations |
| --- | --- |
| State | Save and restore transform and clip. Intersect nested clips. Translate, scale and rotate in logical coordinates. |
| Drawing | Clear, fill and outline rectangles, stroke lines and paths, fill curves, draw images and render glyph runs from measured text. |
| Paint | Select solid colors, gradients, stroke width, joins, caps, opacity, image sampling and source-over composition. |
| Interoperation | Draw an image produced by a completed render pass. Allow a 2D result to become a texture for a subsequent 3D pass. |

Keep one reference set of software results. Define coverage, edge inclusion, color conversion, rounding and clipping before comparing providers. Mark which fixtures require exact bytes and which allow a stated per-channel tolerance. Text measurement, input geometry and line breaks need their own checks.

## Public 3D interface

| Group | Proposed first contract |
| --- | --- |
| Geometry | Vertex and index buffers, explicit attribute layout, triangle lists, indexed and non-indexed draws. Mesh helpers can prepare these buffers. |
| Resources | Texture views, samplers and uniform buffers. Validate binding types, sizes, usage and device ownership. |
| Programs | A vertex stage transforms positions and attributes. A fragment stage computes color. Define stage inputs, outputs and required resources independently of the chosen shader source language. |
| Pipeline | Combine stages, vertex layout, face culling, depth test and write, blending and target formats. Validate once at creation and check compatibility with each pass. |
| Render pass | Specify color and optional depth images, initial clear or load, final store or discard, viewport and scissor. Bind the pipeline and its resources, draw, then end the pass. |
| Submission | Submit a bounded command list with explicit dependencies. Reject simultaneous conflicting uses of an image. Keep completion asynchronous so a slow view cannot block the UI loop. |

**Proposed conventions.** A target uses physical pixels with its origin at the top left. Pixel centers are at half-integer coordinates. After clipping and perspective division, horizontal and vertical coordinates span −1 to +1, positive Y points up, and depth spans 0 to 1. The viewport maps positive Y toward the top of the image. Specify winding before that Y flip. Texture coordinates start at the top left. Keep world units and camera conventions in application or scene code.

Explicitly distinguish opaque output, premultiplied UI images, linear color used by a 3D pass and depth data. For a first mixed frame, resolve the scene to an opaque image in the canvas's color space before drawing the UI overlay. Never treat a depth image as ordinary color. Test conversion exactly once with a known ramp and a partially transparent overlay.

## One frame in a model editor

The following pseudocode illustrates a future asynchronous provider. The [toolkit](toolkit.md) lays out the toolbar and viewport. Convert the viewport to physical pixels using the window scale. Allocate its color and depth images when the pixel size changes. Reuse them until a resize, format change or device loss.

```text
let mut commands = device.Commands();
{
    let mut pass = commands.BeginRenderPass(sceneColor, sceneDepth, clear);
    pass.SetPipeline(modelPipeline);
    pass.SetBindings(cameraAndMaterial);
    pass.SetMesh(model);
    pass.DrawIndexed(model.IndexCount());
    pass.End();
}
let rendered = device.Submit(commands);
```

When the submission succeeds, schedule a paint on the owning UI thread for the current window and viewport generation. The following sketch assumes a compatible image on the same device.

```text
let mut frame = window.BeginFrame();
{
    let canvas = frame.Canvas();
    canvas.DrawImage(sceneColor, viewport);
    canvas.Outline(selection, accent, 1);
    toolbar.Paint(canvas);
}
window.Submit(frame, repaint);
```

Keep the latest completed image until the 2D pass has finished sampling it. Use another target for the next render or wait for reuse permission outside the UI loop. If only the selection changes, reuse the scene image. If a resize supersedes a pending submission, discard its result after completion and free the old resources. A CPU canvas with a GPU scene needs a compatible shared surface or a scheduled readback into a staging image.

Under [G2](graphics.md#what-crosses-the-process-boundary), the compositor receives the finished window surface. It has no dependency on the mesh format, the shaders or the widget tree. A full-window 3D application can present a compatible color target directly when the window adapter supports it.

## Software and accelerated providers

The native [Vulkan adapter](vulkan) uses the system loader only when requested. Windows looks for `vulkan-1.dll` in the system directory. Linux loads `libvulkan.so.1`. The optional adapter uses an off-screen graphics queue with no Vulkan surface or swapchain. The [two shader programs](vulkan/shaders.slurb) are written in Slurb as SPIR-V instructions. Indexed vertices, cropped textures, render passes, a depth target and an explicit readback implement the portable drawing subset.

On startup, the viewer considers integrated and discrete cards in the order exposed by the system's Vulkan loader. It checks queue and format support, then compares the candidate's actual output with the CPU. The [fixtures](graphics/selection.slurb) check occlusion, scissoring, winding, near-plane clipping, perspective-correct sampling, image orientation, padding, tint and alpha blending. The geometry fixture is exact. The nearest-filter color test permits one level per eight-bit channel, and the filtered blend permits three. These bounds account for rounding at multiple operations. A software Vulkan implementation can run the adapter tests but is ineligible for automatic acceleration.

An unsupported size or filter uses the CPU for that batch. A device failure, changed capabilities or a malformed returned layout disables the card. The viewer retains the same batch for software replay. It stays in software until a user selects a card, chooses Retry or reopens the application. The [test provider](graphics/tests/viewport.slurb) exercises rejection and loss without resetting a physical device.

The compositor, 2D canvas and toolkit run on the CPU. The native adapter waits for the GPU and reads the full color image for composition. A general GPU shader compiler, HDR, display timing and an isolated SlurbOS GPU driver remain open work. A crash or indefinite stall inside a native driver call is outside the in-process fallback guarantee.

### Reusing completed frames

The [viewer](viewer/worker.slurb) can keep one completed scene of up to 4,194,304 pixels. A menu highlight can change without rotating the cube. In that case the viewer restores the covered scene with `Canvas.CopyImage`, draws the overlay and submits the bounds of the old and new selection. The copy preserves premultiplied values, including fully transparent pixels, and respects the current clip. A new rotation, texture, provider or view geometry invalidates the old result. Pending full repaints take priority over partial changes.

The [Vulkan adapter](vulkan/resident.slurb) keeps one compatible set of color and depth images, framebuffer, mapped buffers, textures and descriptors per open device. Each new pose clears the targets and sends the geometry again. The target size, draw count, geometry counts, texture extents and filters must match before any storage can be reused. A comparison of the selected texels against a private copy can skip a texture upload. Cropping and row padding never substitute for comparing the pixels themselves.

Retention is limited to 64 MiB per device for the Vulkan memory allocations plus the comparison copy. This excludes the driver’s internal storage, object overhead and viewer images. The copy is optional and requires an input of at most 16 MiB. Larger submissions can render without keeping their buffers. The adapter waits for completion before reusing or releasing the storage. Hiding or minimizing the native view, removing its drawing area or switching off 3D releases the saved scene and calls `Trim`. The device can remain open. A manual retry still has to pass the image checks.

### Measuring the viewer

Run `python desktop/measure_viewer.py` on Windows or `python3 desktop/measure_viewer.py` on Linux. This [offline test](measure_viewer.py) builds the [probe](viewer/probe.slurb) and renders 25 fixed poses of a textured cube per provider. Add `--built --release` to repeat with the same executable and release the buffers after every pose. The two runs write `viewer-measurements.txt` and `viewer-release.txt` under `build/windows` or `build/linux`. Use `--verify` to recheck the [recorded samples](evidence/viewer) with Python alone.

These paired development runs use a 708 × 458 target. Times in milliseconds cover the request through completion of a CPU-readable image, including the first allocation. Recording, the independent CPU reference, pixel comparison, UI composition and display are outside that interval. The CPU rows give the variation between runs without Vulkan.

| Provider | Reuse median / p95 | Release median / p95 | Most differing pixels per pose |
| --- | ---: | ---: | ---: |
| Windows, CPU worker | 32.93 / 37.98 | 31.09 / 40.76 | 0 |
| Windows, NVIDIA GTX 1650 | 9.01 / 10.62 | 12.69 / 16.45 | 2 |
| Windows, Intel UHD | 16.81 / 26.14 | 18.98 / 26.11 | 1 |
| Ubuntu under WSL, CPU worker | 25.53 / 28.19 | 26.21 / 29.49 | 0 |

The first GPU pose uploads 111,408 bytes. Each of the next 24 uploads 816 bytes with reuse and 111,408 without it. Both read back 1,297,056 bytes each time. The comparison saves 2,654,208 bytes of uploads over the sequence. The measured allocation totals including the comparison copy were 4,616,448 bytes on NVIDIA and 4,665,648 on Intel. The rotated scene allows up to 324 of 324,264 pixels to differ due to edge rounding. The qualification fixtures above have separate exact or per-channel checks. Linux exposed a software Vulkan implementation only.

#### Keyboard input and partial updates

Use `--built --input` with a local desktop. Set `SLURB_UI_SCALE` to 100 and 200 on a 100% display to repeat these runs. The hidden native viewer checks a 250 ms idle interval, then posts 25 key events to turn the cube and 25 to move the menu highlight. Each input must visibly change pixels. A full redraw checks the result of each incremental paint outside the timed interval. The log is `viewer-input-<percent>.txt`.

| Host and scale | Turn median / p95 ms | Menu median / p95 ms | Median bytes sent for turn / menu |
| --- | ---: | ---: | ---: |
| Windows NVIDIA 100% | 19.41 / 22.52 | 5.94 / 14.61 | 1,427,328 / 106,496 |
| Windows NVIDIA 200% | 72.16 / 88.34 | 28.03 / 59.76 | 5,709,312 / 425,984 |
| Ubuntu CPU 100% | 37.52 / 41.99 | 6.59 / 9.08 | 1,427,328 / 106,496 |
| Ubuntu CPU 200% | 140.30 / 154.12 | 22.71 / 35.19 | 5,709,312 / 425,984 |

All four runs produced 25 new 3D images for the turns and zero for the menu. The clock starts at the posted key and stops when the host update returns. It excludes the physical keyboard and display scan-out. The idle check observes redraws only. A single sequence cannot predict timing under other loads.

## Joint acceptance tests

- Draw into a 2D image, sample it on overlapping 3D triangles, then overlay a 2D selection. Verify texture orientation, clipping, depth, color and the final bounds at two scales.
- Exercise a non-square viewport, an odd stride and a zero-sized minimized view. Resize while work is pending. Reject stale results without leaking images.
- Reject mismatched target formats, out-of-range indices, overlapping read/write bindings and unsupported features before device submission. Preserve the last completed frame.
- Stop the 3D provider during drawing. Type into a text field, save a document and close the application using the software path. Check memory after repeatedly opening and closing views.
- Track render time, time waiting for images, transfer bytes and input latency independently. Compare an idle view, an animated view and movement of a selection over a static scene.
