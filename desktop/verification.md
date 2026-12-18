# Desktop verification · 16 December 2026

[Watch the SlurbOS session](examples/workspace.mp4) or [compare the two screenshots](presentation.md#try-it-with-a-drawing). The recording shows one real run of Draw and the viewer in a diskless VMware guest. The caption strip below the 1024 × 768 screen was rendered separately in Slurb. The [independent viewer](examples/independent.png) and the [live preview](examples/workspace.png) show different faces on the cube next to identical drawings.

## Scope

| Check | Observed result |
| --- | --- |
| Windows x64 and Ubuntu under WSL | Both self-hosted compiler stages agreed on each host. Both full test runs passed all 126 focused regressions. Both quick runs passed all 39 checks. |
| Graphics and forms | Both hosts rendered the same editable example and five identical PNG files. Native windows, the off-screen form and panels sharing one image were exercised separately. Tests covered 100%, 125% and 200% scaling. |
| No display | A worker received a timer and pipe event. A form rendered to PNG with no display dependencies. The same form rendered after its native window closed produced identical bytes. In SlurbOS, `run snapshot` left `screen` reporting `no frame shown`. |
| Placement | A test reproduced lost pointer capture when a panel could not fit. After the fix, an overlap and an unsatisfiable layout both preserved the original stroke. An attempt to attach the same panel again preserved its original position. |
| Editing | Pointer strokes, pan and zoom, undo and redo, save failures, concurrent edits, Save As, PNG import and export and reopening were exercised. On each host Draw saved and re-exported [65 independent PNG samples](checks/png.slurb) and rejected 47 malformed or unsupported files. In the last repeated package run, eight pairs of editors per host preserved both drawings. Four of those pairs per host had to choose a different name because the suggested one was occupied. |
| Two SlurbOS programs | The split tests exercised focus, divider movement, expanding, restoring and client loss. The [preview test](../kernel/tests/boot/ui/workspace.slurb) checked the page while the pointer was held, release before Save, undo and redo at a changed cube angle, both close orders and page recovery. |

The full suites ran during development. Later changes to placement and the live preview were checked separately through the affected toolkit tests, native examples, rebuilt packages and guest boots. The [run guide](README.md#verification) lists the commands. The [guest guide](guest/README.md#reproducible-checks) distinguishes the guest runs from hosted tests.

## Choosing files

`slurb run desktop/tests chooser` runs the [Draw client](apps/tests/chooser.slurb) and edits a second window while an owner waits. On Windows the [test driver](apps/tests/chooser/windows.slurb) used the real system dialogs on an isolated desktop. Open, Save, Export and Cancel returned to Draw without replacing or creating a document. On Ubuntu the [private portal](apps/tests/chooser/linux.slurb) checked 23 requests, including immediate replies, a stalled service, Escape while waiting, unrelated signals, accent and space handling, and invalid or nonlocal URIs. A separate run used an unavailable bus. The test machine had no running desktop portal. Interaction with an installed third-party portal remains unverified.

## Graphical approvals

The [guest run](../kernel/tests/boot/ui/desk.slurb) exercised two desktop sessions in one boot. The installed reader could open the approved file. Edit and a neighboring document were denied. The approved folder included a later file, and revocation blocked the next launch. Both runs returned to the original free-page count. On Windows and Ubuntu the [browser](desk/tests/browser.slurb) covered 100%, 125% and 200%. [Kernel checks](../kernel/tests/permissions.slurb) exercised concurrent reviews, changed code and resources, a busy queue, cancellation, a closed panel, competing approvals and user boundaries.

## Assistive service checks

Two independent clients read a hidden form, found the customer field and its value João, checked the physical dimensions of Milk, transferred focus and invoked the application's handlers. Both verified that a disabled Order button refused another order. The application then replaced its panel. An old reference failed even though the same window had another Next button at the same position and ordinal. A fresh reference activated Finish. Each client read the Balance slider at 15, changed it to −5 and checked the result. Each service reported Read and Edit as radio buttons and updated both checked states after selecting Edit. AT-SPI sent checked notifications for both the previous and new choices.

* The [Windows client](apps/tests/access/windows.slurb) used MSAA at 100%, 125% and 200%, including screen hit testing.
* The [Linux client](apps/tests/access/linux.slurb) used libatspi and the registry on a temporary private bus at 100%, 125% and 200%. It selected two characters and received focus, selection, checked state and child change events.
* These are native API checks. The [SlurbOS reader](reader/README.md) is checked separately through caption pixels, an opt-in COM2 stream and Windows synthesis in memory. Native screen reader walkthroughs and audible playback still need evaluation.

## Local outputs

| File | SHA-256 |
| --- | --- |
| `build/windows/slurb-desktop-windows-x86_64.zip` | `0ae42bdf54b3deb7b52b9ef1d178e1e5da5844bef4fb061b868d7745451c0ab0` |
| `build/linux/slurb-desktop-linux-x86_64.tar.gz` | `097100ebcbaedf28294cce82ae1dd5a08b54456cdd8647e8f5a13cf049a1652e` |
| `build/uefi/SlurbOS.iso` from Linux | `e8afb563d1aa9890bcb09e06c16336842e07c0bed3a2f324d8e093a2be3e5486` |
| SlurbOS ISO from Windows | `3505cacdc1287b041707d9fcbfaa5640ec21eaff655c7282ec52587e31c7187c` |

The complete 3,105,350-byte guest program archive was identical across hosts. The two ISO images differed by two bytes in the EFI executable, one in the linker version and one in the PE checksum. These identifiers describe the tested builds. A rebuild can change them.

## Hosted desktop frames

Run `slurb run kernel/tests/hosted frames --all-frames` after building the hosted OS. The [diagnostic adapter](../kernel/tests/hosted/frames.slurb) links a separate executable with frame recording enabled. The ordinary build emits no pixel data. The test saves input scripts, PNG frames, rectangles and checksums to the platform's `screen-traces` build folder. Each final image must match the kernel's own frame hash. Use `--input PATH` to replay another script ending with `screen`, `pages` and `halt`.

These runs on Windows and Linux produced identical RGB pixels across all 66 presentations. Bytes below count the rectangles copied into the 1024 × 768 hosted screen. They exclude application-to-compositor copies, the diagnostic stream, window-system transport and monitor timing.

| Session | Presentations | Earlier row copies | Rectangular copies | Final hash |
| --- | ---: | ---: | ---: | --- |
| Launcher | 1 | 3,145,728 | 3,145,728 | `05ea52ea` |
| Coffee order | 7 | 19,435,520 | 7,411,056 | `84ad6b94` |
| Open beside | 16 | 46,247,936 | 17,547,776 | `721a8093` |
| Move divider and switch | 22 | 60,698,624 | 30,134,448 | `db1a2300` |
| Restore windows and focus | 20 | 53,510,144 | 23,974,364 | `ffec5960` |

In the order test, typing one letter used to mark 1,024 × 676 pixels. Clipping text, retaining the stationary pointer and submitting the changed columns reduce that to 358 × 30 pixels, or 42,960 bytes. The [mixed-client checks](../programs/wincheck.slurb) exercise version 1.0 beside 1.1, invalid rectangles, partial first frames, obsolete submissions and staging pixels outside the submitted area.

## Limits of the results

* With six checks running at once, three Windows compiler probes exceeded their 30-second limit. One timed out again with the VM stopped. The quick runner now starts at most three checks at a time. The Windows reruns passed all 39 checks with the original time limits.
* One earlier Windows stress run timed out waiting for the first editor to signal a clean save. The timeout did not recur in the instrumented runs or in the final package checks. Its cause remains unknown. The test now uses current window bounds and reports the titles, sizes and folder contents on timeout.
* During a separate replacement experiment on the Windows drive mounted in WSL, two concurrent reads briefly reported a missing file. All 300 completed replacements were readable. The native [publication guards](drawing.md#publication-and-png) coordinate Draw processes. Unrelated tools can bypass them.
* A VM and scripted input establish behavior under the cases tested. The [native graphics checks](rendering.md#measuring-the-viewer) cover off-screen rendering on two physical Windows adapters and a CPU-only Linux viewer. [Paired inputs](rendering.md#keyboard-input-and-partial-updates) measure the time from a posted key to a native window update at two scales. Run `slurb run desktop/measure_viewer --verify` to check the original inputs and frame records. Hardware display timing, a SlurbOS GPU driver and full screen reader walkthroughs remain on the [roadmap](roadmap.md).
