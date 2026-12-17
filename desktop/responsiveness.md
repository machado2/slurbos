# Drawing while SlurbOS is busy

**17 December 2026.** A SlurbOS build running beside Draw exposed two problems on a single virtual CPU. The file checker could read an entire file before returning to the scheduler. A CPU-bound compiler could also run for a whole time slice between the short requests needed to show a pen stroke.

The ordinary file checker now reads at most one sector per visit. The trial scheduling changes stay in the measurement image. They cut pen delay substantially but failed the provisional build-time budget. Neither automatic block sharing nor a change to the compression policy is enabled by these results.

[Run the experiments](../kernel/tests/response/README.md) or check the [serial transcript](../kernel/tests/evidence/response/serial.log) against the [run settings](../kernel/tests/evidence/response/run.json) and [image manifest](../kernel/tests/evidence/response/image.json). The harness validates every trial before comparison. Times below are in milliseconds unless marked otherwise.

## What the timing means

VMware ran one virtual CPU with 256 MiB of RAM, a temporary SlurbFS RAM volume and no data disk. Each trial started a fresh compositor, Draw and its workers in the same boot. Work started at the first white page, after spawning and workspace preparation. Neither startup nor a cold compiler load contributes to the reported times. The saved run starts with the idle and single-workload checks. The paired comparisons then alternate their order. There is no random seed.

Every 20 ms the test makes another pencil position due. It measures how long each of the 128 points takes to appear in a successful framebuffer update. It includes delayed input polling. When one frame contains several points, each keeps its original timestamp. The test requires visible ink, Undo back to white paper, successful background work, and all process frames and commitments back after close. The compiler produces 3,717,735 assembly bytes. The guest compares later outputs with the first and the host checks the length and checksum. Copy trials check four passes over 512 KiB. The mixer produces and checks 128 blocks of 960 samples.

Each guest tick is 10 ms. Zero means the events fell within one tick. The median of four trials can fall between ticks. The percentiles are medians of per-trial nearest ranks. Brackets contain the minimum and maximum across trials. A missed block means the software mixer reached or crossed its next 20 ms deadline. Physical input latency, monitor scan-out, host windowing and audible output are outside the measurement.

## What improved

| File checking during copy | p50 | p95 [range] | p99 | Late blocks | Copy [range] | Most sectors read per visit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Whole chain (`w`) | 0 | 150 [130–220] | 205 | 50/512 | 890 [820–900] | 1,054 |
| One sector (`f`) | 0 | 0 [0–0] | 90 | 0/512 | 810 [800–830] | 1 |

[Storage](../kernel/core/storage.slurb) saves the block, generation, index, next sector and remaining length between visits. It pauses for queued I/O and forgets the scan before reusing a header or remounting. Mount still verifies the full chains. [Service checks](../kernel/tests/services.slurb) cover damage late in a long chain, pausing, recovery and slot reuse. One synchronous sector can still be slow on a physical disk.

An idle view ran for 2.60 seconds with 16 dispatches, none in the middle 2.30 seconds, and no framebuffer copies after startup. The pencil alone showed 128 successive positions with p50/p95/p99 of 0/0/60 ms. Adding the mixer gave 0/0/60 ms with one late block. These are single observations. Idle dispatch counts do not measure power consumption.

## Why the scheduler stayed unchanged

The [budget](../kernel/tests/response/README.md#before-comparing-policies) requires a p95 gain of at least 10 ms and 10%, no more than 10 ms p99 regression, no more late blocks, at most 5% longer builds and copies, and continued background progress. Four pairs in both orders are required for each workload. The 5% limit is provisional.

| Workload and policy | p50 | p95 [range] | p99 | Ink frames | Late blocks | Build [range] | Copy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compile (`c`) | 2,775 | 3,935 [3,880–7,030] | 4,035 | 6 | 512/512 | 3,985 [3,930–7,020] | — |
| Compile with pending input and mixer priority (`x`) | 0 | 120 [110–120] | 200 | 123 | 1/512 | 4,215 [4,140–7,560] | — |
| Mixed (`m`) | 3,230 | 4,390 [4,360–5,130] | 4,460 | 6 | 512/512 | 4,190 [4,180–4,760] | 5,305 |
| Mixed with both priorities (`y`) | 0 | 225 [210–720] | 315 | 118 | 2/512 | 4,900 [4,610–9,210] | 5,450 |
| Mixed, deferred compression (`l`) | 2,975 | 4,135 [4,110–4,320] | 4,215 | 6 | 512/512 | 4,015 [3,980–4,200] | 4,955 |
| Same deferral with both priorities (`z`) | 0 | 220 [90–220] | 290 | 119.5 | 3/512 | 4,520 [4,430–4,840] | 5,105 |

With compilation and the mixer, the compiler took **5.77% longer**. Mixed work adds the copy and pressure jobs. Build time increased by **16.95%** there and **12.58%** with automatic compression deferred. Copies took 2.73% and 3.03% longer. The longest observed ready-queue wait for the compiler or copier in these six groups was 50 ms. All jobs finished. One mixed trial with priority still had a 1,960 ms p99. The wide ranges and small sample size rule out a precise prediction for another machine.

In single diagnostic trials, giving priority only to sound met all 128 deadlines but left p95 pen delay above four seconds. Giving priority only to pending ink missed every mixer deadline. The trial boost knows the exact processes and observes the actual ink. A general scheduler would need to identify the relevant work without knowing what a particular application draws.

## Memory under pressure

A separate [allocator probe](../kernel/tests/response/heap.asm) checks a large allocation after reuse in the guest. It fills and releases 1 MiB, recommits it and checks for stale data. Reserving the span no longer touches all 256 pages in advance. This check was added after the paired timing runs below and does not contribute samples to them.

The pressure worker requests that the pager cool 64 pages sixteen times and checks their contents after each pass. During setup the controller leaves 1,536 pages of commitment capacity above the emergency reserve. A cold hint can fail when compression slots fill. The copy of the data must still be intact. All four runs per row met the content checks.

| With pencil and mixer | p95 | p99 | Late blocks | Pager time [range] | Restores | Peak compressed pages | Peak bytes saved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary policy (`r`) | 45 | 125 | 3/512 | 130 [100–140] | 789 | 256 | 1,038,906 |
| Compression off (`j`) | 0 | 50 | 0/512 | 5 [0–10] | 0 | 0 | 0 |
| Automatic work deferred at soft pressure (`k`) | 25 | 115 | 3/512 | 70 [60–80] | 1,024 | 64 | 259,713 |

Pager time sums the guest ticks observed in paging work. The restores are from RAM. No trial wrote to swap. Peak bytes saved compare payload against uncompressed pages and exclude bookkeeping. With compression off no hint succeeded, so there was less work and no space benefit. Deferral let every explicit hint succeed but saved less space. Tests with [backed and exhausted commitments](../kernel/tests/services.slurb) and [a real paging extent](../kernel/tests/README.md#hypervisor-sessions) are separate from these timing runs.

## Sharing installed files

The hosted experiment links the real storage and loader code into a temporary test kernel. It installs two identical 624,902-byte executables in 39 immutable blocks apiece, each with a small manifest. Each run uses a fresh 16 MiB RAM volume with 31,743 allocatable data sectors. [Windows](../kernel/tests/evidence/response/windows.json) and [Linux](../kernel/tests/evidence/response/linux.json) each ran four pairs in both orders. The order was `01100110` on each host.

| Host and variant | Data sectors after scan | Scan [range] | Open both images | Private change | Recovery sequence |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows independent | 2,516 | 2.5 [1.9–3.1] | 289 | 533 | 9,545 |
| Windows shared | 1,258 | 500 [477–550] | 284 | 470 | 9,879 |
| Linux independent | 2,516 | 1.9 [1.6–1.9] | 249 | 428 | 7,945 |
| Linux shared | 1,258 | 458 [455–496] | 253 | 439 | 8,489 |

The table shows median wall times between host records. Recovery includes all eight interruption cases, remounts, byte comparisons and preparation for the next case. It excludes the subsequent full-volume test. Sharing saved 1,258 data sectors, or 644,096 bytes. That is half the data sectors for identical copies in this representation. It took an extra 5,032 reads, 81 writes and 81 flushes for comparison, publication and cleanup. Directory slots, occupied even when data are inline, are outside the data-sector count.

Each scan compares all bytes after matching size, position, trust domain and a short fingerprint. Changing a heap limit and updating the executable checksum while keeping a reader open took another 33 sectors. Both versions passed loader checks. A deliberately misleading match and a cross-domain reference failed. An application cannot use this test kernel to issue arbitrary reads. The experiment models the trust check locally. The [permission tests](permissions.md#try-the-current-implementation) exercise actual application rights separately.

All 16 runs injected stops before publication, after a header write, after a flush and after commit for the changed block and its manifest. After remount, each executable was exactly the expected old or new version. Filling every data sector made the next update fail. Both originals survived remount and either installation could then be removed independently after freeing space. An existing reader could still read the last image after both installations were gone. Releasing it and remounting left zero occupied data sectors.

These tests do not cover physical power loss during reclamation, simultaneous updates or realistic package duplication rates. A practical installation policy would also need to justify the directory cost and latency on ordinary application sets. The test store stays isolated.
