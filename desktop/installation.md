# Offline applications in SlurbOS

A SlurbOS program can be one executable or a folder. A folder opens the program named `Run` or one with the same name as the folder. When both exist, give the path to a specific executable. Direct launch works even with an empty launcher index.

## Use the system toolkit or ship a private copy

[Palette](examples/palette/palette.slurb) is an installed desktop application. It uses its own [color library](examples/palette/swatches.slurb) and the same controls as the built-in apps. Try it in a fresh SlurbOS guest.

```text
mkdir Apps
mkdir Apps/Colors
mkdir Apps/Colors/Libraries
install Palette Apps/Colors/Run
install Swatches Apps/Colors/Libraries/Swatches
libraries Apps/Colors
desktop
```

Choose **Installed apps**, open Colors and use the arrow keys to change the selected color. Close with Ctrl+W. In the shell, `run Apps/Colors` opens the same program directly. Add a private toolkit with `install Toolkit Apps/Colors/Libraries/Toolkit` and compare the output of `libraries Apps/Colors`. The `localpalette` example requires a private toolkit. The default app searches locally first, then in `/System/Libraries`, then uses the toolkit supplied in the boot image. An incompatible file stops loading at the path shown.

The [guest package builder](guest/modules.slurb) can compile the app and its libraries together or use the compiler interfaces alone. From the project root after building Slurb, run

```sh
slurb run kernel/image/check packages build/sdk
slurb run kernel/image/check packages build/colors desktop/examples/palette/swatches.slurb --make-library Swatches --use build/sdk/Toolkit.slmd
slurb run kernel/image/check packages build/colors desktop/examples/palette/palette.slurb --use build/sdk/Toolkit.slmd --use build/colors/Swatches.slmd
```

Add `--origin Toolkit=system` or `--origin Toolkit=private` to both client builds to require one location throughout the graph. Distribute the executable and its private libraries. The `.slmd` files are compiler inputs. For an app without a display use `--console`. Windows and Linux [native bundles](bundle) include their Slurb libraries beside the executables.

The [class loader](../kernel/core/libraries.slurb) links `SLX3` applications and `SLL2` libraries at launch, checks signatures and nested class layouts, and gives each process its own writable state. The system supplies the protected runtime. The combined image must fit 4 MiB and may contain up to 16 modules. The guest currently installs assets included in the boot image. Loading plug-ins into an already running process remains open.

A compatible update to the **system toolkit** preserves approvals and private preferences within a boot. After a restart with a different toolkit, the affected apps need a fresh approval. The kernel compares the original app and its other libraries, accounting for the addresses filled in by the loader. Adding a private toolkit or changing an app or private library requires fresh approval. Pending confirmations still cover the exact bytes originally reviewed.

## Try two libraries with the same name

Use a fresh [SlurbOS test image](../README.md#run-slurbos). The examples in [programs/offline](../programs/offline) are compiled from Slurb and included with the development image. No network or package registry is involved.

```text
mkdir Applications
mkdir Applications/Swatch
mkdir Applications/Swatch/Libraries
install swatch Applications/Swatch/Run
install ink Applications/Swatch/Libraries/Ink
install tone Applications/Swatch/Libraries/Tone
mkdir Applications/Picker
mkdir Applications/Picker/Libraries
install picker Applications/Picker/Run
install copper Applications/Picker/Libraries/Ink
apps
libraries Applications/Swatch
run Applications/Swatch
run Applications/Picker
```

Swatch prints `Tone ready`, `Ink ready`, `Swatch ready` and `swatch indigo`. Picker prints `Copper ready` and `picker copper`. The first program passes an index to `Ink.Color`. The second calls a different version that takes no arguments. In a hosted kernel use `libraries` to check the same resolution. Only the UEFI guest executes these new machine-code images. The hosted kernel runs its own linked twins.

Try `install delayed Applications/Swatch/Libraries/Tone` on that disposable example. The next `run Applications/Swatch` identifies the exact file and says that `Tone.Level` has an incompatible suspension effect. A call that might yield would break the assumptions of the synchronous caller. No initializer runs. Restore the example with `install tone Applications/Swatch/Libraries/Tone`.

## Opening an installed window

On a fresh SlurbOS test volume, try the following commands.

```text
mkdir Applications
mkdir Applications/Paint
install studio Applications/Paint/Run
desktop
```

Press I in the launcher, choose the Paint entry and press Enter. Change the interface size with Ctrl+Shift+I. Close Draw, press Escape on the empty desktop and run `apps clear`. Open the installed application again. Its private size setting follows this installation. `permissions` still shows no document grant on a clean session. The [guest check](../kernel/tests/boot/ui/installed.slurb) also verifies that a secondary user cannot launch the same program with an unapproved file.

The [builder](guest/link.slurb) marks a graphical application's entry with a short jump over `SLUI`, version 1 and a zero flags byte. The trusted launcher reads that hint from directory metadata and checks the full staged image on demand. An ordinary graphical launch has a display endpoint and a nontransferable settings handle. The entry declaration conveys no trusted role. Only a byte-for-byte match with the supplied Draw image receives the editor's dedicated writer and picker roles.

## Programs, folders and discovery

| Command | Result |
| --- | --- |
| `programs`, `components` | List the built-in executables and the additional example app and library files. |
| `install NAME [DEST]` | Copy a named file from the image to the current folder or the specified destination. This can replace an existing file. Use it only on an intended target. |
| `libraries APP` | Resolve the graph and display the actual provider paths, without starting the program. |
| `run APP` | Open an entry or a folder directly. Installed copies of the built-in Draw, Coffee and viewer images have a window adapter in the guest. See [approved launches](permissions.md#try-the-current-implementation) for user-scoped file rights. |
| `copyapp APP NEW` | Copy an executable or an entire app directory, including libraries and resources. The copy has an independent installation identity. |
| `moveapp APP NEW` | Move an installation to a new path on this volume. A complete same-object move can keep approvals and pins. Both operations refuse an occupied destination. |
| `apps`, `apps refresh`, `apps clear` | Show the available apps, rebuild the list or discard its cache. These commands never grant file access. |
| `pin APP`, `unpin APP` | Add or remove a personal shortcut for this boot. Pinning an already listed app leaves one entry. |

The current discovery roots are the user's `Applications` folder and the operator's shared `/Apps` folder. A secondary user's `/` in the shell denotes that user's home. Only an explicit program argument can name a shared app under `/Apps`. The [index](../kernel/core/applications.slurb) stores object identities and is invalidated on directory changes. Replacing code, pinning or editing a file never creates a grant. A fresh copy at the same path cannot reclaim another object's pin.

The transfer planner checks lengths and collisions, creates folders first and publishes the executable last. If an operation fails with a known outcome, it can unwind the completed steps. An indeterminate disk result stops cleanup and asks the user to inspect both locations. A large directory move spans multiple file transactions. A power cut between them can leave a partial tree. This differs from a single version-checked document replacement.

For in-place updates, rollback, importing old saves, portable copies and removal, follow the [application data guide](lifecycle.md).

## Resolution rules

* Ordinary imports look in `Libraries` beside the entry. If the requested file is absent, the resolver tries `/System/Libraries`. An existing incompatible candidate is an error.
* A private import requires the local file. A system import uses only the system location. Shared imports name a release explicitly, for example `/Shared/Ink/12/Ink`. Two releases can coexist.
* Calls to `Console` and `User` bind to the immutable system stubs from the image. The loader reserves `Platform` and `Channel`. A private library cannot take their place.
* Transitive imports follow the same rules, rooted at the application. The current shell directory, saved documents and private settings never become extra search paths. Cycles and conflicting provider identities stop startup.
* The compiler's signature and suspension effect must match for every imported symbol. The [resolver](../kernel/core/components.slurb) chooses providers, checks their headers and records, patches the call slots and determines initialization order before creating a process. Each `int Init()` runs once, after its dependencies. A nonzero result stops startup. The entry is `int Main()`.
* A [grant](../kernel/core/access.slurb) covers the complete linked image and its provider identities. Live handles also require the same approved object revisions. Only a compatible system toolkit update can reuse the approval after changing provider code. Transport checksums only detect damage. Approval compares the actual bytes.

## Building a component

After building Slurb, run these from the repository root.

```sh
slurb run kernel/image/check component programs/offline/swatch.slurb build/example.slx --app
slurb run kernel/image/check component programs/offline/ink.slurb build/Ink
slurb run kernel/image/check component programs/offline/swatch.slurb build/shared.slx --app --origin Ink=shared/12
```

These commands produce individual files on the host. The [image builder](../kernel/image/components.slurb) also places the example files in a separate archive in the boot image. The guest shell currently installs named image assets. It cannot browse arbitrary host paths.

**Scalar profile.** The loader supports read-only, position-independent x64 stack16 modules, up to 16 linked modules including the OS stubs, 384 symbol records per module, simple scalar and text contracts, and a 4 MiB final image. The built-in desktop programs use the [static runtime](guest/README.md#build-and-startup). The separate class profile above supports writable storage and synchronous calls.

The `SLX2` application and `SLL1` library headers contain an ABI tag `S641`, module name, image sizes, optional startup offsets and the counts of exported and imported records. Numbers are little endian. An 80-byte header precedes 96-byte records and code. Each record carries the module, function, signature, effect, origin, shared release and code offset. Imported functions have a five-byte jump stub with an empty displacement. The guest validates every range before using an offset. It constructs a checked flat `SLX1` image in supervisor memory and hands those same bytes to the existing process loader.

Use `slurb run . --check offline_applications` after the hosted build and `slurb run kernel/tests/boot vmware --offline` after building the ISO. Both compare [complete transcripts](../kernel/tests/models/offline.slurb). The guest also checks actual program output and private settings without opening a window. The [kernel tests](../kernel/tests/permissions.slurb) check malformed records with valid transport sums and recovery at every in-process step of a sample copy and move.
