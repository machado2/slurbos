# Slurb 0.1 for x86-64

Unpack the archive into a writable directory and keep its layout intact. The toolchain needs NASM and GNU binutils on the executable search path. Use x86-64 MinGW binutils on Windows, including `as` and `dlltool`. On Linux, native calls and deferred library loading use the x86-64 glibc runtime.

From the extracted directory, run `bin/slurb --version` on Linux or `.\bin\slurb.exe --version` on Windows. To use the commands below from other directories, add this installation's `bin` directory to your search path.

## Try the compiler

Run these commands from the extracted directory with `bin` on your search path.

```text
slurb check compiler/examples/inventory.slurb
slurb test compiler/examples/recovery.slurb
slurb build --debug compiler/examples/inventory.slurb
```

The last command prints the path to the executable. Run that file to try the example. Debug builds include source lines for GNU binutils. Release mode is the default.

For a package, pass the directory containing `slurb.toml`. Select a target with `--target NAME`. Each project keeps its binaries and local cache under `build/slurb`. Keep any generated shared libraries next to the executable. Use `slurb abi OLD NEW` to compare two shared-library releases.

## Try the data library

The [data library](../../language/library/README.md) includes its source, client tests and a streaming ledger. The tests generate their own input. On Linux the time tests also compare available system zone files with the host.

```text
slurb test language/library/tests
slurb test language/library/ledger
slurb build language/library/ledger --target ledger
```

The [language specification](../../language/docs/specification.md), [detailed rules](../../language/docs/language.md), [native contracts](../../language/docs/compiler.md) and [examples](../../compiler/examples) are included. The [MIT license](../../LICENSE) applies.
