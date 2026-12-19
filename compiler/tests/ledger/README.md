# Slurb data 0.1.0 verification

The [library](../../../language/library/README.md) and [ledger](../../../language/library/ledger) use the hosted Slurb 0.1 compiler. Each test package imports the checked shared library as an application would. The tests create the UTF-8 sequences, calendar transitions, TZif files, balances and reference collections during the run.

## Reproduce on Linux x86-64

Start in a fresh source tree with NASM and GNU binutils on the search path. The benchmark uses GNU time. The optional comparison with the system needs installed zone files. The generated tests run without them.

```sh
uname -r
nasm -v
ld -v
sh bootstrap.sh
export PATH="$PWD/build/linux:$PATH"
slurb --version
slurb test language/library/tests
slurb test language/library/ledger
slurb run compiler/tests/ledger --bench
slurb run compiler/tools/package
```

Use `slurb run . --test` for the quick tier. The [root build](../../../build.slurb) stages the data library once and runs its five test programs in separate directories. `slurb run . --full-test` also checks the actual ledger executable with redirected input and builds the archive. The full system tests need an X11 display. The benchmark remains separate so timing never decides conformance.

When preparing sources for Linux with Git on Windows, use `git -c core.autocrlf=false -c core.eol=lf archive --format=tar -o sources.tar HEAD`. The first full run used a Windows export with CRLF in the X11 Compose fixture. The native input probe exited with status 5. The same executable passed with the tracked LF bytes. A Linux checkout already supplies those bytes.

| Work and dependency | Positive case | Failure or boundary case | Command |
| --- | --- | --- | --- |
| Collections on M08 | Compare 3,000 keyed operations and over 4,000 queue operations to vectors. Check stable sorting, binary search, owned items and lazy batches. | Missing key, empty queues, zero stride and stepping beyond the last int | `slurb test language/library/tests --target collections` |
| Numerics on M08 | Compare signed operations with native integers, round-trip a 300-digit value, test decimal ties, merge centered moments and replay a seeded stream. | Zero divisor, inexact division, invalid scales and syntax, empty statistics and invalid roots | `slurb test language/library/tests --target numbers` |
| Text on M08 | Compare all 1,112,064 scalar encodings with the runtime and decode them incrementally. Check leftmost longest spans with alternatives and exact ranges. | Malformed leads, continuations, overlong forms, surrogates, truncation, unsupported escapes and empty repetition cycles | `slurb test language/library/tests --target text` |
| Calendar on M08 | Check leap boundaries in years 1–9999, then round-trip each second around both changes of a synthetic half-hour zone. Read generated 32-bit and 64-bit TZif data and compare installed rules to Linux. | Impossible dates, unordered transitions, nonexistent times, ambiguous readings, unspecified history, invalid indices and truncated TZif files | `slurb test language/library/tests --target time` |
| Locales on Calendar, Text and Numerics | Check pt-BR and en-US dates, grouping, signs and currency totals with dates out of order. | Keep BRL and USD separate. Two 0.005 entries produce one cent. An invalid row fails before printing totals. | `slurb test language/library/ledger` |
| Ledger on all five modules | Split the UTF-8 bytes of a scalar across two 16 KiB reads and handle EOF without LF. Check that profiling leaves output intact. | Invalid bytes, amount and leap date return 1 with the line on standard error and no report. | `slurb run compiler/tests/ledger` |

## Ledger workload v1

[The generator](../../../language/library/ledger/dataset.slurb) cycles through 25 accounts, two currencies, two dates and four decimal amounts. Every 100 rows contribute exactly 1.010 to each of 50 balances. The two input sizes hold the group count fixed. Reports include one header and 50 balances for each locale. The [runner](check.slurb) checks SHA-256 of both input and output. It discards the generated files when it finishes.

| Rows | Input bytes | Input SHA-256 | Report SHA-256 |
| ---: | ---: | --- | --- |
| 10,000 | 320,000 | `cefad16f3ae1db68e06d10ee7e4fb6c880fe4123fa078733452ddbbfaca04f19` | `adece15762cbd3b779372d7c6b898eeacf80e9411af66fc72a8a161b6c38d8ac` |
| 100,000 | 3,200,000 | `3491177f8dbad9511f6ea1ee2a17d171d5f10b4a1ed516e73428e4f811c6da03` | `374957c2db34c7c89e7a2e1bdcc0393977a94a0f2bc1094e3369a3e52fe6c01d` |

The monotonic wall clock includes process launch, the GNU time wrapper, input, aggregation and both reports. Generation, compilation and digest checks are outside the timed interval. GNU time reports peak resident memory in KiB for the ledger process. `SLURB_HEAP=profile` counts allocations served by the Slurb runtime, including reused blocks. It excludes native library allocations and its own exit diagnostic. The separate `SLURB_HEAP=count` run poisons freed storage and checks outstanding blocks.

## Test host

The 19 December 2026 run used an Intel Core i7-10750H, Ubuntu 26.04 LTS on WSL2, Linux `6.18.33.2-microsoft-standard-WSL2` x86-64, Slurb 0.1, NASM 3.01, GNU ld 2.46 and glibc 2.43. NASM was on the path through `$HOME/.local/bin`. No installed Slurb compiler was used for bootstrap.

The five client programs passed in release and debug builds. Each release executable also reported `heap live 0` when run directly with `SLURB_HEAP=count`. Eight installed zone files agreed with `localtime_r` for known periods, sampling from Unix second −2,600,000,000 through 5,000,000,000 in steps of 17,777,123 seconds. The host comparison first exposed rejection of entire files containing an unspecified period. A generated regression now checks that valid history on the other side of such a period remains usable.

### Installation check

The clean Linux run with LF took 310.02 s for `sh bootstrap.sh` and 1,901.56 s for `slurb run . --full-test`. The latter completed through UEFI image creation with all 133 focused regression checks passing. Release and debug conformance reports each recorded 339 passes and zero failures. The separate quick tier passed all 52 checks.

Two source-only bootstraps in different directories produced the same compiler stages, driver, archive, library and ledger. An unpacked Linux archive built and passed the five clients without the checkout on its search path. The library and ledger matched the checkout builds byte for byte, and `slurb abi` found the same 379 contracts. A Windows archive also passed the five clients and built and ran the ledger.

| Linux artifact | SHA-256 |
| --- | --- |
| Stage 2 and stage 3 | `00bd66d79174980f0a82cbfa7257c279b935200f81c83779fe792c7676b1c112` |
| Driver | `fd1d0a4242d261ececb85b4bd5dbfafc154a1b13e6e49339ffc5b3d6892d5a73` |
| Toolchain archive | `b96cb2ae6c25a686b5ef33b28af893857c3df64b16fc68be7ee7d96da91fbf48` |
| libdata.so | `b0be5435e50c4d3090855cc60d69133321db9534f032db91a5c21eeb6ec0c691` |
| Ledger | `b2a36ed8afb9d497fd7cbe5b5149e3714b10a8583e6bb7d39575ce8340df0df3` |

After the Linux build above, compare a local installation with the checkout.

```sh
slurb build language/library/ledger --target ledger
original="$PWD/language/library/ledger/build/slurb"
dest=$(mktemp -d)
tar -xzf build/linux/slurb-0.1-linux-x86_64.tar.gz -C "$dest"
cd "$dest/slurb-0.1-linux-x86_64"
bin/slurb test language/library/tests
bin/slurb test language/library/ledger
bin/slurb build language/library/ledger --target ledger
installed="$PWD/language/library/ledger/build/slurb"
bin/slurb abi "$original/libdata.so" "$installed/libdata.so"
cmp "$original/libdata.so" "$installed/libdata.so"
cmp "$original/ledger" "$installed/ledger"
```

### Ledger results

These release runs were measured alongside other compilation and test work. Compare workloads on the same machine under similar load.

| Rows | Run | Elapsed µs | Rows/s | Peak RSS KiB | Slurb allocations |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | 1 | 140,644 | 71,101 | 1,864 | 1,375,597 |
| 10,000 | 2 | 148,614 | 67,288 | 1,728 | 1,375,597 |
| 10,000 | 3 | 170,059 | 58,803 | 1,768 | 1,375,597 |
| 100,000 | 1 | 1,424,988 | 70,176 | 1,712 | 13,706,097 |
| 100,000 | 2 | 1,596,873 | 62,622 | 1,852 | 13,706,097 |
| 100,000 | 3 | 1,556,300 | 64,254 | 1,856 | 13,706,097 |

With 50 balances, the median throughput was 67,288 rows/s for 10,000 rows and 64,254 rows/s for 100,000 rows. Peak resident memory stayed below 2 MiB on both inputs. Increasing the number of accounts would also increase the storage needed for balances.
