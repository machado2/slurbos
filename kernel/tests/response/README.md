# Desktop response experiment

This experiment boots a private UEFI image with one virtual CPU. The [builder](build_image.py) copies the normal boot archive, puts a test worker in Coffee's slot, links a [heap probe](heap.asm) in the off-screen sample's slot and adds a test driver. The probe dirties and releases 1 MiB, then checks every page after allocation. It runs the guest allocator linked into Slurb programs. The ordinary SlurbOS image, scheduler and programs on disk stay unchanged. The test refuses an attached SlurbOS storage volume. It uses the guest RAM volume for copies.

## Before comparing policies

An optional scheduling change needs to earn its place. Until a user budget is chosen, use these conservative thresholds.

* Run the baseline first. Compare paired trials on one machine, in both orders, with the same image, software renderer and 128-event path. Require at least four pairs and report the dispersion. Keep the raw logs.
* A candidate must reduce the median trial's 95th percentile by at least one 10 ms tick and 10% under both compilation and the mixed load. The median 99th percentile may grow by at most one tick.
* Median compiler and copy times may increase by at most 5% in the affected scenarios. No extra missed software mixing deadlines across paired trials. Reject a run with starvation, invalid ink, incomplete work, inconsistent output or unrecovered pages.
* Compare each memory or storage policy separately. Preserve recoverability, isolation and a working emergency reserve. A space saving on a repeated file alone is insufficient to select an always-on policy.

## What is timed

The real compositor and Draw open a 640 × 432 scratch page. The [controller](timing.slurb) starts the trial on the first white canvas. After that, a synthetic pencil point becomes available every two guest ticks for 128 positions at 50 Hz. The input source replaces the platform device queue at the normal poll boundary. The rest of input delivery, control dispatch, painting, composition and framebuffer copy are real.

The test observes the three-pixel stroke one row above the arrow. Only a successful presentation covering the correct coordinates in the expected ink counts. The two measurements per point are time from the original due tick to polling, then time from that same tick to ink on the framebuffer. Several points may first appear in one frame. Late arrivals keep their original timestamps. Release, Undo, a check for white paper, close and page accounting end the trial.

Each tick is nominally 10 ms. A zero result means both events fell in one tick. The measurement excludes device sampling before the poll queue, scan-out, the host window and host screenshot capture. Latency percentiles use the nearest rank.

The [audio workload](workload.slurb) mixes two triangle waves into alternating memory buffers. Each block contains 960 mono 16-bit samples at 48 kHz. Its deadline is the next 20 ms boundary. Late blocks are counted and completed. These are software production deadlines. Audio hardware, output buffers and audible glitches remain unmeasured.

The compiler translates its own source in a separate process. Preparation of its workspace precedes the trial. Its completion time ends on process exit. The controller retrieves the assembly after the trial, checks a checksum and compares each later compilation byte for byte against the first one. The copy worker copies a 512 KiB file four times. After completion the test verifies every byte in both files.

Under memory pressure the controller reserves otherwise available memory until 1,536 pages remain above the emergency reserve. A worker repeatedly marks 64 dirty pages cold and checks their data after touching them again. Pressure in this experiment comes from outstanding commitments. Reserved pages and the active working set are counted separately.

## Repeat the comparisons

Use the [build prerequisites](../README.md) and run from the repository root. The saved observations can be checked with Python only.

```sh
python kernel/tests/response/test_results.py
python kernel/tests/response/results.py kernel/tests/evidence/response
python kernel/tests/response/sharing.py --read kernel/tests/evidence/response/windows.json kernel/tests/evidence/response/linux.json
```

For a fresh run, first build the ordinary image. Use `python3` on Linux. The first three commands can run in Ubuntu on the same checkout as the Windows VMware runner. Keep the entire `build/uefi` directory from one build together. Do not rebuild during a trial.

```sh
python build.py
python kernel/tests/response/build_image.py
python kernel/tests/response/test_results.py
python kernel/tests/response/run.py ipabudgnehvsrjkkjrrjkkjrfwwffwwfcxmylzzlymxcxcymzllzmycx
```

The final command runs VMware and prints the directory under `build/response-*` with the image, hashes of inputs, machine settings, compiler signature, serial transcript and per-trial results. Use `results.py` with that directory. It verifies the expected image and output, recalculates all percentiles from the individual points, and tests budgets. Several directories from the same image and VM settings may be supplied in order. Keep shorter runs for diagnosis. Failed runs have no valid summary.

| Workload | Baseline | Experiment keys |
| --- | --- | --- |
| Idle, pencil, pencil plus mixer, compiler plus mixer | `i p a b` respectively | Each runs on a fresh set of processes |
| Copy, pencil, mixer | `f` | `w` checks a full chain of file sectors each visit |
| Pressure, pencil, mixer | `r` | `j` disables compression, `k` defers automatic work at soft pressure without disk swap |
| Compile, pencil, mixer | `c` | `u` input, `d` audio, `g` both, `v` pending input, `x` pending input and audio |
| Compile, copy, pressure, pencil, mixer | `m` | `n e h s y` in the same order |
| Mixed with deferral | `l` | `z` pending input and audio |

The [scheduling variants](policy.slurb) run on one CPU. Only a ready process can move to the front. The short input boost ends at the next observed ink or two ticks. The pending variant continues for already admitted but invisible input, with an expiry two ticks after admission. They share the same per-window limit of two charged ticks every ten ticks and respectively 256 or 1,536 promotions. A process already at the front needs no promotion. The mixer variant gives the ready mixer up to twelve turns at the front per tick and halves the ordinary quantum while it runs. No timing variant changes the rendering quality. The shipping scheduler has no access to the ink observer or the identities of the test workers.

The raw log stores `poll/ink` delays per point, in guest ticks. `stalls` sums measured pager work, `refaults` includes restores from memory and `out` counts pages written to swap. `middle` counts dispatches from tick 20 through 249. `buildwait` and `copywait` measure the longest sampled runnable delay, excluding I/O waits. A candidate is rejected above 25 ticks. `buildgap` and `copygap` also include time blocked. `frames` counts presentations carrying fresh ink, `redraws` includes cursor updates. The report combines per-trial nearest ranks by median. A fractional tick can occur when averaging the two middle observations.

## Repeat the storage experiment

On each host, build the normal hosted OS before running the isolated [block experiment](blocks.slurb). The test links against the local hosted objects. It has no persistent disk, host file inputs, network or installation access.

```sh
python build.py
python kernel/tests/response/sharing.py 01100110
```

Each digit starts a new process. Zero keeps independent blocks and one shares equal blocks. The script writes `build/windows/sharing.json` or `build/linux/sharing.json`. Each row records the elapsed microseconds between received records, cumulative sector I/O, barriers and occupied data sectors. Host scheduling and pipe delivery affect the wall times. Both versions use the same manifest and immutable 16 KiB block representation. Compare these two variants only. Neither is a timing baseline for the ordinary single-file loader.

Every run compares the images byte for byte, forces a misleading hash match, checks a wrong domain, exercises a private change, injects failures during block and manifest publication and remounts the full volume. Removing either application must preserve the other. Removing the last application with a live reader must preserve its bytes until release. The final remount must show no allocated data sectors. See the [measurements and limits](../../../desktop/responsiveness.md).
