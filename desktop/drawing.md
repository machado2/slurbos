# Slurb drawing format

**D2.** Slurb Draw uses `.sdraw` for an editable document. It imports and exports still PNGs. The renderer also supports old binary P6 images. A program can pass any of these formats to `ReadRaster` when it needs only an image, such as the [3D texture viewer](viewer/main.slurb).

## Version 1

A document contains exactly one full-size opaque RGB layer. Its layer ID is 1. Optional annotations can already travel with the picture. An editor must fail to open an unsupported document before replacing its current drawing. In particular, flattening an unfamiliar layer stack on Save would destroy the author's work.

All integers below are unsigned, big endian and four bytes wide unless a different width is given. The eight signature bytes are `53 4c 44 52 0d 0a 1a 0a`. The first four spell `SLDR`. Each subsequent record contains a payload byte count, four ASCII letters, the payload and a CRC-32 over the letters followed by the payload. The checksum uses the reflected polynomial `0xedb88320`, initial and final XOR `0xffffffff`. The check value for ASCII `123456789` is `0xcbf43926`. There is no alignment padding.

| Order | Record | Payload |
| --- | --- | --- |
| 1 | `HEAD` | Version 1, width, height and flags 0, in that order. Exactly 16 bytes. |
| 2 | `LAYR` | Layer ID 1, encoding 1 or 2, then all samples. |
| 3 | Optional annotations | A lowercase initial and three ASCII letters. The payload is opaque to this version. |
| 4 | `DONE` | Zero bytes. The file ends after the checksum. |

Pixels start at the top left. Store rows from top to bottom and samples from left to right. Omit the image stride padding. Encoding 1 stores a red, green and blue byte for each pixel. Encoding 2 stores a sequence of four-byte runs. Each run contains the number of consecutive pixels (1 through 255), red, green and blue. A run cannot cross a row. The encoded pixel payload must fit the raw RGB size. The writer chooses runs only when they save space. It rejects a translucent source to avoid silently losing alpha.

Both dimensions must be between 1 and 16,384 and the total area must fit 4,194,304 pixels. Encoded annotations, including their record overhead, take at most 65,536 bytes in at most 256 records. The largest version 1 file is 12,648,516 bytes. The SlurbOS client has a smaller budget of 1 MiB per file and 349,525 decoded pixels. An edit can make a compressed drawing larger. A refused publication leaves the old file and the unsaved edit intact.

## Version 2 and pixel layers

[Version 2](graphics/layers.slurb) uses the same signature, record framing, coordinates, checksum, annotations and terminator as version 1. The `HEAD` contains the four words 2, width, height and layer count. Exactly that many `LAYR` records follow, from the bottom of the drawing to the top. The optional annotations follow the last layer.

| Offset in a layer | Field | Accepted values |
| --- | --- | --- |
| 0 | Layer ID | Unique within the document, 1 through 2,147,483,647 |
| 4 | Encoding | 3 for raw pixels, 4 for runs |
| 8 | Visibility | 1 for visible, 0 for hidden |
| 12 | Opacity | 0 through 100 percent |
| 16 | Name length | 1 through 64 scalar values |
| 20 | Name | One big-endian word per Unicode scalar. Exclude C0 and C1 controls, DEL, line and paragraph separators, invalid scalars and names empty after trimming. |
| After the name | Pixel data | Full page, including invisible or fully covered pixels, without row padding |

Store four premultiplied bytes per pixel in alpha, red, green, blue order. Each color component must be at most the alpha. Encoding 4 prefixes each pixel with a one-byte repeat count from 1 to 255. Runs cannot cross a row. A layer's encoded samples cannot exceed its raw size. To display the layers, begin with transparent black. For each visible layer, multiply all four components by that layer’s opacity, round to the nearest integer with ties rounded up, then composite source over destination. The checkerboard belongs to the editor and stays out of the file.

The format allows at most 32 layers, 4,194,304 pixels per layer and 8,388,608 across all layers. This permits two layers on the largest page. The size bound including record overhead and annotations is 33,629,232 bytes. The guest currently allows 349,525 pixels per layer and 1,398,100 in total. Its separate 1 MiB file limit still applies.

After feeding a [`DrawingReader`](graphics/drawing.slurb), inspect `Layered()`. For version 2 use `FinishLayers(ref info)` to take the editable `Vector<PixelLayer>`. Use `SdrawLayers` to encode those layers with the original annotations. The single-layer `Finish` and `ReadSdraw` reject version 2 so an editor that understands only version 1 cannot erase the stack by saving. The read-only `ReadRaster` and `FlattenLayers` return the composed image. A texture viewer can use either version.

The [editor history](apps/book.slurb) gives each completed stroke a new pixel buffer for the selected layer. A metadata change keeps the existing buffers. Revisions share immutable pixels and the editor releases a buffer when no retained revision references it. Choosing a layer has no effect on the dirty flag. Undo and redo cover strokes and layer changes. The selection and history are private to the running editor.

## Extending a drawing

A lowercase initial promises that the annotation remains safe to copy when pixels change. Keep the exact tags, payload bytes, order and repetitions. `meta` is available for application metadata. Version 1 assigns no text encoding or keys to it. The current UI does not edit annotations. Use a future required record or a new version for anything that changes rendering, such as blend modes or color profiles. Do not encode a required feature inside an optional annotation. Older editors reject unknown required records, flags, layer IDs or encodings.

The [streaming reader and writer](graphics/drawing.slurb) and [checksum code](graphics/chunks.slurb) are shared by all three systems. The public reader takes a total length and a pixel limit. Feed bytes with `Put` and call the appropriate finish method once. A successful finish transfers the layer and replaces the caller's `DrawingInfo`. An invalid stream must be discarded. `ReadSdraw` handles a complete version 1 file. To write the edited pixels, carry the original info into `Sdraw`.

```slurb
let mut notes = DrawingInfo();
let mut layer = ReadSdraw("Cove.sdraw", ref notes);
layer.Store(0, 0, Rgba(15, 115, 114, 255));
let document = Sdraw(in layer, in notes);
let export = Png(in layer, Rgba(255, 255, 255, 255));
```

## Import a PNG

Open a still PNG with Ctrl+O or pass its path to Draw. The image becomes one editable layer called **Image**. The eraser makes pixels transparent. Save proposes a new Slurb drawing, leaving the PNG available as a source. For example, opening `Cove.png` suggests `Cove.sdraw` for Save and `Cove copy.png` for Export. A name collision leaves the edits open. After a successful save, Ctrl+S updates the new drawing. This is the [working default for D10](questions.md#first-application).

[Save As after opening coast.png in SlurbOS](examples/draw-png-import.png) proposes `coast.sdraw` in the same folder. The list still shows the original PNG.

For an image in memory, call `DecodePng(in bytes, pixelLimit)`. A file client can construct `PngReader(byteCount, pixelLimit)`, feed each byte to `Put` and take the completed image once with `Finish()`. Choose `ReadRaster(path)` when the file may also be a Slurb drawing or PPM. The strict `ReadSdraw` entry point accepts only single-image Slurb drawings.

The [reader](graphics/pngreader.slurb) accepts still [PNG](https://www.w3.org/TR/png-3/) images in grayscale, indexed, RGB and grayscale or RGB with alpha. It handles the legal bit depths for each type, all five row filters, multiple consecutive IDAT chunks and Adam7 interlacing. It compares transparent color keys at the source precision, then scales each channel to eight bits and premultiplies the colors. It skips ancillary metadata, including color profiles, so rendering is not color managed. Animated PNGs and unknown critical chunks are rejected.

The [decompressor](graphics/inflate.slurb) implements [zlib](https://www.rfc-editor.org/rfc/rfc1950) with stored, fixed and dynamic [DEFLATE](https://www.rfc-editor.org/rfc/rfc1951) blocks in Slurb. It packs compressed data into 64-bit words, retains up to 32 KiB of byte history and decodes two scanlines at a time. Each pass requests exactly its expected filtered bytes. Extra output, invalid tables, references before the window, unfinished blocks, bad CRC or Adler checksums, missing end markers and trailing data fail the read. The reader caps input at 33,629,232 bytes and output at 4,194,304 pixels. The guest adapter reduces these limits to 1 MiB and 349,525 pixels.

[Independent fixtures](check_png.py) cover packed samples, empty passes, transparency, sixteen-bit color keys, stored and compressed blocks, a literal-only dynamic tree and malformed streams with valid outer checksums. The storage test compares each saved layer and re-exported PNG with the expected samples. The preview test also loads a separately encoded interlaced PNG on the cube.

## Publication and PNG

[Draw's actions](apps/actions.slurb) associate a save ticket with a particular edit. [Native staging](native/store.slurb) writes a new sibling, flushes it, then publishes it. A new name or export must be unused. Opening a P6 file keeps P6 on Save while the drawing remains flat. If a layer edit requires version 2, Draw offers Save As and refuses PPM for the layered document. Save As selects the destination format from the new name. `RasterExtension` recognizes `.sdraw`, `.ppm` and `.png` with any mixture of uppercase and lowercase ASCII letters. When writing, a PNG name is reserved for Export. The offline `WriteRaster` helper writes a single `.png` or `.ppm` image directly and rejects other extensions.

A leading `*` in the [window title](apps/session.slurb) means that the current committed edit differs from the saved revision. Undoing back to the saved revision clears it, as does successfully saving the current edit. Exporting an image leaves it intact. A failed save or a cancelled Save As keeps the previous name and edit state.

A layer opacity preview has its own composite image. The layer values, undo history, save snapshot and texture sent to another app continue to describe the committed page. Releasing the thumb records at most one change. Canceling discards the preview.

On native hosts [each document](apps/writer.slurb) can submit one write at a time. The worker owns a snapshot. Editing, undo and redo can continue while that snapshot is encoded and published. If the document changed in the meantime, the newer revision remains unsaved. A failed operation restores the proposed name for retry. Closing a window with an outstanding write waits for the result. Escape cancels that close request and leaves the write running.

On Windows and Linux, [Browse](toolkit.md#choosing-a-file) changes the proposed path only. Draw runs the same checks for paths typed by hand and paths returned by the chooser.

The [native document adapter](apps/storage.slurb) reads at most 33,629,232 bytes into a packed snapshot. Ctrl+O reads and decodes on an executor worker while the existing window remains editable. Escape suppresses the pending new window. A failed open restores the proposed path. Reads use 64 KiB blocks and stop on excess input. After staging and flushing a new revision, Draw guards the target, checks its length and every byte against the last successful open or save, and holds the guard through publication. A mismatch, a missing file or a busy guard leaves the edits in memory and offers Save As with a new name. A successful copy becomes the new target of Save.

[Windows](native/store-windows.slurb) creates an exclusive delete-on-close sibling ending in `.slurb-save.lock`. A preexisting sibling is left alone. [Linux](native/store-linux.slurb) locks the regular file with nonblocking `flock`, refuses a final symlink and checks that the name still refers to the locked device and inode. These guards coordinate Draw processes on the same target. They cannot make the native comparison and rename atomic against other tools or all aliases. A program that bypasses the guard can change the file in that interval.

During local tests under WSL, a concurrent reader on the mounted Windows drive could briefly observe a missing name during `renameat2`. The completed replacements remained readable. The [two-editor test](check_bundle.py) waits for the editor to confirm a successful save before opening the result and comparing pixels. On any filesystem, a reader that observes an unavailable document must preserve its own unsaved work.

On SlurbOS the editor copies the submitted pixels and, for editable files, the annotations and layer records into [bounded shared blocks](guest/mail.slurb). The [worker](guest/writer.slurb) has its own address space and receives write access to the selected destination only after all blocks have been submitted. It compresses and encodes the snapshot while the editor handles input. The [guest adapter](guest/storage.slurb) publishes a complete, version-checked file in one system call. The launcher can grant independent empty destinations for PNG export and Save As. All files must be distinct. Saving a copy changes the active file only after the kernel accepts the expected version of the new destination. The editor checks the completion ticket and applies the same clean revision rule as on the hosts. See [guest handles](guest/README.md#processes-and-file-handles).

The [PNG encoder](graphics/png.slurb) produces 8-bit RGB over opaque paper with `Png`, or straight-alpha RGBA with `PngAlpha` and `WritePng`. Draw picks RGBA if the visible page contains any translucent pixels. It writes one `IDAT` stream with filter 0 and an Adler-32 checksum. Repeated pixels can use fixed Huffman DEFLATE codes with a distance of three or four bytes. The encoder checks a conservative size estimate first and uses stored blocks for small or noisy frames. For `n = height × (1 + channels × width)`, the output is bounded by `63 + n + 5 × ceil(n / 65535)` bytes. A 640 × 432 opaque export always fits the guest limit. RGBA may exceed it for complex drawings. A rejected export leaves the previous destination intact. PNG import remains open.

Run `python compiler/driver.py test desktop/graphics --target codecs` and `python desktop/tests.py storage`. The [independent checks](check_files.py) parse the records, decompress PNG data, compare samples and try malformed files with valid checksums. `python desktop/tests.py native` also drives the Export button and shortcut, checks an existing destination and reopens the saved original. It opens the same file in two windows, checks the conflict dialog during editing and close, and verifies both versions on disk. The storage probe also synchronizes two separate writers, forces a busy guard and moves a document after opening it. Use `python desktop/bundle.py --native` to [test two packaged processes](check_bundle.py) against one document. It checks the exact edits before and after accepting Save As.
