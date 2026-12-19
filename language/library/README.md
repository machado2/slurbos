# Slurb data library 0.1.0

The `slurb-data` package builds five modules in one checked shared library. It uses Slurb 0.1 on Linux x86-64. The library and ledger also build on Windows x86-64. Only the Linux tests consult installed zone files. All code, format choices and generated test inputs belong to the project under its [MIT license](../../LICENSE).

## Run the ledger

From the repository or unpacked toolchain root, with `slurb` on the search path, run the following commands on Linux.

```sh
slurb build language/library/ledger --target ledger
printf '%s\n' '2024-02-29|Café|BRL|1234.005' '2024-03-01|Café|BRL|0.005' \
  '2024-02-29|Books|USD|-15.5' | language/library/ledger/build/slurb/ledger
```

```text
pt-BR 29/02/2024 - 01/03/2024 (3)
Books | USD | -US$ 15,50
Café | BRL | R$ 1.234,01
en-US 02/29/2024 - 03/01/2024 (3)
Books | USD | -$15.50
Café | BRL | R$1,234.01
```

[The ledger](ledger/book.slurb) reads UTF-8 from standard input in 16 KiB blocks. Use one `YYYY-MM-DD|account|currency|amount` per line. LF and CRLF work, and the last line may end at EOF. The 4,096-byte limit excludes LF and includes an optional CR. Use a nonblank account without control characters or pipes. Spaces and case are significant. Amounts use a decimal point and an optional leading sign. A malformed row produces a line diagnostic on standard error, exit status 1 and no report.

The date range covers all rows, in any order. Each (account, BRL or USD) pair gets its own balance. Both reports display the same money. Rounding to cents happens once, using nearest with ties to even. Storage grows with the distinct groups, their exact totals and the report. The input history is discarded.

## Link an application

Add the following dependency to the application's `slurb.toml`, adjusting the path relative to that file. The driver builds the library and stages it beside the executable.

```toml
[dependencies]
slurb-data = { path = "../language/library", target = "data" }
```

Import the types used in declarations as well as the operations. For example, a decimal has a `BigInt` coefficient. The [ledger manifest](ledger/slurb.toml) and [client tests](tests/slurb.toml) contain complete examples.

```slurb
module Invoice;
import Numerics.BigInt;
import Numerics.Decimal;
import Numerics.Rounding;
import Numerics.ParseDecimal;
import Locales.Currency;
import Locales.Locale;
import Locales.FormatMoney;

[OnUnhandled(Std.ReportUnhandled)]
int Main() {
    let a = ParseDecimal("23.335");
    let total = a.Add(in ParseDecimal("1.01"));
    Print($"{FormatMoney(in total, Currency.BRL, Locale.PtBR, Rounding.HalfEven)}\n");
    return 0;
}
```

## Collections

[Containers](collections.slurb) and [algorithms](algorithms.slurb) take ownership of inserted values. A comparator takes two `in T` loans and returns a negative number, zero or a positive number. Supply a consistent total order. `CompareText` uses exact UTF-8 order. The ledger passes it through a local lambda.

- `OrderedMap<K, V>` and `OrderedSet<T>` keep sorted vectors. `LowerBound` returns the first index whose key is at least the query, or the count. Lookup is logarithmic and inserting or removing can move a linear number of elements. `Put` returns true for a new key and replaces the value on equality. `Get`, `KeyAt`, `ValueAt` and `At` clone their results. An absent `Get` raises `CollectionError.MissingKey`.
- `StringSet` uses the foundation hash dictionary. `Items` has no ordering guarantee. Union, intersection and difference construct new sets.
- `Queue<T>` drains in FIFO order with amortized constant time per operation. `MinQueue` drains integer priorities from smallest to largest in logarithmic time per operation. Both expose `Push` and `Next`. An empty queue returns `None`.
- `Range(first, limit, stride)` is half-open. `Batches<T>(source, size)` pulls just enough values for each batch. Zero stride and nonpositive sizes fail. Use the edition's lazy `Map` and `Filter` adapters on these iterators.
- `StableOrder` returns a permutation of indices in O(n log n) time with O(n) scratch space. `Sorted` clones values in that order. `LowerBound` searches a sorted vector with the same comparator.

## Numerics

[BigInt](integer.slurb) uses signed magnitude with little-endian base-1,000,000,000 limbs. Use `Integer(long)` or `ParseInteger`. Zero has no sign. `Compare`, `Add`, `Subtract`, `Multiply`, `Divide`, `Remainder`, `DivRem` and `Shift10` work without a fixed precision up to the runtime's vector and memory limits. Division truncates toward zero and the remainder has the dividend's sign. `DivRem` returns the quotient and writes the remainder to its second argument. A zero divisor raises `NumericError.DivisionByZero`.

[Decimal](decimal.slurb) stores a coefficient and a scale of 0 through 1,000,000. `ParseDecimal` accepts an optional sign, one or more ASCII digits and an optional point followed by one or more digits. `Text` preserves the fractional places. Addition and subtraction use the greater scale. Multiplication adds the scales. `Compare` compares numeric values. `Round` and `Divide` require the result scale and an explicit `Rounding` mode.

| Mode | Rule |
| --- | --- |
| Exact | Fail with `NumericError.Inexact` if any discarded digit is nonzero |
| TowardZero, AwayFromZero | Choose the nearer or farther endpoint relative to zero |
| Floor, Ceiling | Choose the lower or higher endpoint |
| HalfEven, HalfAway | Choose the nearest endpoint, resolving ties toward an even last digit or away from zero |

[Scientific functions](science.slurb) use binary64. `Abs`, `Finite`, `Sqrt`, `Hypot`, `Log` (natural) and `Exp` are table-free approximations with no guarantee of correctly rounded final bits. Negative square roots, nonpositive logarithms and NaNs passed to the latter four functions raise `NumericError.Domain`. `Statistics` accepts finite observations, updates centered moments online and merges independent groups. `Variance(true)` and `Deviation(true)` use the sample divisor. Too few observations raise `NumericError.Empty`. As with normal double arithmetic, intermediate products can overflow.

`Random(ulong)` emits a repeatable SplitMix64 stream. `Unit` uses the top 53 bits for [0, 1), and `Below(n)` uses rejection for [0, n). `MinStd` multiplies by 48,271 modulo 2,147,483,647 with a seed in 1 through 2,147,483,646. Both generators are for simulation only.

## Text

[UTF-8](utf8.slurb) has no normalization, case folding or character database. `EncodeScalar` appends one valid scalar. `Utf8Decoder.Push` returns `None` while incomplete and `Some(int)` on completion. Call `Finish` at EOF to detect truncation. A failing byte is consumed and clears the pending sequence. `DecodeUtf8` checks a byte vector. `TextBuilder` accepts strings and scalar values.

[Regex](regex.slurb) compiles exact literals, explicit inclusive ranges, negated brackets, grouping, alternation, `.` (any scalar), `^`, `$`, `?`, `*` and `+`. Use a backslash for punctuation or `\n`, `\r` and `\t`. There are no implicit character classes, captures, backreferences or counted repetitions. Unsupported escapes fail. Patterns allow 16,384 scalars and 64 levels of parentheses. `Matches` checks the entire input. `Find` returns the leftmost longest `Span` with zero-based scalar positions and an exclusive end. The machine follows reachable instructions once per scalar and keeps scratch storage proportional to the pattern.

## Calendar and Locales

[Dates and durations](calendar.slurb) use the proleptic Gregorian calendar, years 1 through 9999, and whole seconds. Day 0 is 1970-01-01. Weekday 0 is Sunday. `LocalTime` represents wall time without an offset. Its `Seconds` coordinate is relative to midnight at the epoch. `FromSeconds` reverses it, including negative values. `Plus` and `Until` on local times use wall arithmetic. For elapsed time across an offset change, operate on resolved Unix seconds.

[TimeZone](zone.slurb) accepts an initial offset in seconds east of UTC and strictly increasing `Change(instant, offset)` calls. `Repeat` optionally ends the list with a pair of yearly rules. Each `AnnualRule(month, week, weekday, clock, after)` uses the wall clock before the change. Week 5 means the last such weekday. The [transition tests](tests/time.slurb) construct a half-hour gap and fold. `Local` maps a Unix instant to a wall reading. `Resolve` returns all matching instants in ascending order. An empty vector indicates a gap. Choose explicitly among multiple results in a fold.

On Linux, [LoadZone](tzif.slurb) reads a relative name under `/usr/share/zoneinfo`. The package ships no zone data. `ParseZone` reads TZif versions 1–4 with Unix seconds and explicit POSIX footer rules (month/week/day, Julian or ordinal dates). With no footer the last explicit offset continues. A `-00` designation marks just that part of the history as unknown. `KnownAt` returns false there, `OffsetAt` raises `TimeError.Unspecified` and `Resolve` returns only known instants. Applications can likewise start with `TimeZone.Unspecified()` or call `MarkUnknown` between changes.

Leap-second files and omitted daylight rules are unsupported. The parser limits files to 16 MiB, transitions to one million and footers to 4 KiB. See [RFC 9636](https://www.rfc-editor.org/rfc/rfc9636.html) and [POSIX TZ](https://pubs.opengroup.org/onlinepubs/9799919799/basedefs/V1_chap08.html).

[Locales](locales.slurb) provides hand-written `PtBR` and `EnUS` formatting. `FormatDate` uses day/month/year or month/day/year. `FormatNumber` groups digits and retains scale. `FormatMoney` takes BRL or USD, the locale and a rounding mode. It uses an ASCII space between symbol and amount in Brazilian Portuguese.

## Verify

```sh
slurb test language/library/tests
slurb test language/library/ledger
```

Use `--target numbers`, `--target collections`, `--target text` or `--target time` on the first command to select a group. The time group checks generated data on both hosts and compares available Linux zones with `localtime_r`. From a source checkout, run `slurb run compiler/tests/ledger` for CLI checks. Add `--bench` on Linux for three measured runs of each pinned dataset. This needs GNU time at `/usr/bin/time`.
