# Slurb assembly bootstrap

The assembly seed compiles a single `Main` function. The [SlurbOS build](../../README.md#run-slurbos) also assembles a variant with [bridge.inc](src/bridge.inc) to compile the first stage of the [compiler written in Slurb](../mvp/compiler.slurb).

The seed checks a source file and writes machine instructions, relocations, unwind records and type metadata directly into a native object. [seed.asm](src/seed.asm) contains the compiler entry point. [runtime.asm](src/runtime.asm) starts compiled programs and reports arithmetic overflow. Both call the operating system directly.

## Build and test

Run from the repository root on x86-64. Install NASM and GNU binutils for the host target. Linux uses `ld`. Windows needs a PE-capable `ld`, `dlltool` and `as` on PATH to build import libraries for Kernel32 and Shell32. The native Slurb driver runs the tools and tests.

### Linux

```sh
sh bootstrap.sh
build/linux/slurb test compiler/bootstrap/tests
out=compiler/bootstrap/build/linux
"$out/slurb" check compiler/bootstrap/examples/choose.slurb
"$out/slurb" emit compiler/bootstrap/examples/choose.slurb "$out/choose.o"
ld -e _start -o "$out/choose" "$out/runtime.o" "$out/choose.o"
status=0
"$out/choose" || status=$?
test "$status" -eq 37
```

### Windows

```powershell
.\bootstrap.cmd
.\build\windows\slurb.exe test compiler/bootstrap/tests
$out = "compiler/bootstrap/build/windows"
& "$out/slurb.exe" check compiler/bootstrap/examples/choose.slurb
& "$out/slurb.exe" emit compiler/bootstrap/examples/choose.slurb "$out/choose.obj"
ld -e _start --subsystem console -o "$out/choose.exe" "$out/runtime.obj" "$out/choose.obj" "$out/kernel32.a"
& "$out/choose.exe"
$LASTEXITCODE
```

By default the script compiles [choose.slurb](examples/choose.slurb) and links it as `program` or `program.exe` in the host output directory. The example computes `6 * 7`, subtracts five and exits with status **37** without printing anything. Pass `--source path/to/file.slurb` to build another file. Omit `--test` to skip the suite.

Both compiler builds accept `check SOURCE.slurb` and `emit SOURCE.slurb OUTPUT`. Use the lowercase `.slurb` suffix on both hosts. The output suffix chooses the object format independently of the host. Use `.o` for Linux and `.obj` for Windows. Link with the runtime and tools for the selected target. The CLI returns 0 on success, 1 on a source or I/O error and 2 on a usage error. Emission writes to a temporary file beside the destination and replaces it only after successful compilation and writing.

## Source subset

```slurb
[OnUnhandled(Std.ReportUnhandled)]
int Main()
{
    let mut answer = 40;
    if (answer < 42) {
        answer = answer + 2;
    }
    return answer;
}
```

| Feature | Accepted form |
| --- | --- |
| File and entry | UTF-8, optional BOM, `//` and non-nested `/* ... */` comments. Optional `module Name;`, the standard handler attribute, then exactly one parameterless `int Main()` |
| Locals | `let name = expression;` and `let mut name = expression;` infer `int` or `bool`. Blocks scope names. A nested block may shadow an outer name. Only mutable locals accept reassignment |
| Integers | Decimal literals, parentheses, unary signs, multiplication, addition and subtraction with checked signed 32-bit arithmetic. An out-of-range literal is a compile error. Arithmetic overflow reports `Overflow` and the position of the failing operator at runtime, then exits with status 1 |
| Conditions | `true`, `false`, `!`, integer ordering, and equality/inequality of like types. `if` requires a Boolean. Only the selected branch executes |
| Control flow | Braced blocks, `if (condition) { ... }` with optional `else { ... }`, and `return expression;`. All paths from `Main` must return an integer |

The seed accepts up to 1 MiB of input, 256 local declarations per file and 96 levels of parser recursion. Identifiers are ASCII. Diagnostics count lines and UTF-8 byte columns from one. For malformed UTF-8 the compiler reports the byte offset from the beginning of the original file, starting at zero.

The [MVP compiler](../../kernel/MVP.md#compiler-and-static-link) also supports calls between functions, loops and imports. Generics, ownership checking, asynchronous execution and the full standard library remain on the [roadmap](../../language/docs/roadmap.md).

## Object and runtime contract

| Object | Private ABI ID | Result and error addresses | Unwind sections |
| --- | --- | --- | --- |
| ELF64 AMD64 | `slurb-seed-sysv64-1` | `rdi`, `rsi` | `.eh_frame`, `.rela.eh_frame` |
| COFF AMD64 | `slurb-seed-win64-1` | `rcx`, `rdx` | `.pdata`, `.xdata` |

The runtime calls `slurb_seed_Main` with two pointers. Status 0 in `eax` means the first pointer received a signed 32-bit result. Status 1 means the second received two unsigned 32-bit words, the line and byte column of an overflowing operator. The runtime prints the single available frame to standard error. Boolean locals and temporaries use normalized four-byte spill slots.

Each object contains `.text` and a read-only `.slmeta` record with the schema-1 `SLMD` envelope. The payload records the target, ABI, module, scalar layouts, entry contract, locals, mutability, stack offsets and suspension effect. The seed has no imports. Its private profiles cannot be linked as full [edition modules](../../language/docs/compiler.md). The full toolchain must verify the objects that supply each import before linking.

## Implementation and verification

- [Lexer](src/lexer.inc) validates the entire input, including comments. [Parser](src/parser.inc) resolves block scopes and checks types and return paths.
- [Instruction emitter](src/native.inc) patches forward branches and the shared epilogue. [Object writer](src/object.inc) fills the target headers, relocations and metadata.
- [Linux](src/linux.inc) and [Windows](src/windows.inc) adapters own process arguments, file operations, diagnostics and exit.
- The [conformance suite](tests/conformance.slurb) uses the shipped CLI. It checks invalid input, boundary sizes, preservation of an existing object, deterministic output in both formats, metadata, unwind relocations and linked host execution. It exercises branch selection, lexical shadowing, comparisons, precedence, overflow positions and frame sizes. Run it on both hosts to execute both native ABIs.

### Cross-host verification

On 12 December 2026, the suite passed in a clean source tree on Windows x86-64 and Ubuntu x86-64 under WSL. Both used NASM 3.01. Each host compiled [choose.slurb](examples/choose.slurb) to both formats. The two ELF objects matched byte for byte, as did the two COFF objects. Both natively linked examples exited with 37.

| Object format | SHA-256 for this bootstrap revision |
| --- | --- |
| ELF64 | `f5926a9e275c9cb8374f48a7d96d07e89e4502a52fecf060f80bc41b2fc17963` |
| COFF | `1687c685213a80b7406e97918b2bfab78c24b777b77e7d1ad01e63269e1ab779` |

To repeat the comparison, run the suites above. On Windows emit an additional `choose.o` and compare its SHA-256 with Linux's `program.o`. On Linux emit `choose.obj` and compare it with Windows' `program.obj`. These observations cover the synchronous compiler and its private ABI. The [Linux release checks](../../language/docs/roadmap.md#m02--establish-the-linux-build-and-release-checks) and [SlurbOS boot tests](../../kernel/roadmap.md) have separate acceptance requirements.
