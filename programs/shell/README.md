# The SlurbOS shell

At the prompt, `copy A B` copies the file named `A` to `B`. Add braces when you want to use the value of a variable. Use ordinary Slurb when the task needs a loop, a function or a program.

## Try it

Build from the repository root with `python build.py --host-only` on Windows or `python3 build.py --host-only` on Linux. Start `.\build\windows\slurbos.exe` or `./build/linux/slurbos`. The [UEFI image](../../README.md#boot-the-iso) starts the same shell. Type these lines at its prompt.

```text
echo first > A
copy A B
let folder = "my docs";
mkdir {folder}
move B {folder}
list "my docs"
let files = previous;
files[0].Name
files[0].Size
```

The results are `"B"` and `6`. The newline written by `echo` is the sixth byte. The name and size came from a `Vector<Entry>`. The table only controls how those values appear on screen.

Define a new command at the same prompt.

```text
[Command("backup")] void Backup(string p) {
    copy {p} {$"{p}.bak"};
}
backup A
read A.bak
save backup.slurb 2
read backup.slurb
remove A.bak
source backup.slurb
```

The last line recreates `A.bak` and prints `first`. Type `halt` to exit, or `poweroff` or `reboot` in a virtual machine. `startup` shows whether a start opens the shell or the desktop. The operator changes it with `startup shell` or `startup desktop`. The hosted shell and a diskless guest use a private RAM filesystem. They have no access to the host's files. Check `disk` before relying on persistence. The marked test disk can retain files across reboots. History, variables and the working directory last for one boot.

## Words and values

| Input | Meaning |
| --- | --- |
| `copy A B` | Both arguments are literal names, even if a variable called `A` exists. |
| `copy "two words" B` | The source path contains a space. |
| `copy {path} B` | Evaluate `path` once and pass one argument. A space or semicolon inside the value stays data. |
| `list {folder} \| sort name` | Use a computed directory as a pipeline input. The resulting rows are available as `previous`. |
| `Files.Copy(path, "B");` | Make the equivalent typed call through the shell prelude. |
| `copy {path} {$"{path}.bak"};` | Compute the destination with ordinary string interpolation. |
| `copy A B;` | The final semicolon is optional for this prompt command. Statements in source require it. |

Simple file commands can run directly. Expressions, declarations, blocks and calls with braced arguments go through the Slurb compiler. A failed compilation never launches an external program. Use `run NAME` to launch an installed program. Use `which NAME` to check where it will come from. No implicit word splitting, environment substitution, filename expansion or execution takes place inside a value.

The compiler also understands `[Command("name")]` in a regular Slurb module. It binds a unique local command spelling to one non-generic function with owned arguments. In a command statement, bare words containing letters, digits, `_`, `-`, `.` or `/` are strings. Quote other literal text with double quotes. Use braces for a typed value, including a number. A local of the same name shadows that spelling. An ordinary function call keeps its normal meaning. The file verbs in this guide come from the [shell prelude](prelude.slurb). A standalone application supplies its own commands, as in [commands.slurb](../../compiler/examples/commands.slurb).

## Installed applications

Use `apps` for the current launcher list and `run APP` for a direct launch. `libraries APP` shows the exact providers an executable or folder would use. The [offline walkthrough](../../desktop/installation.md) covers `install`, `copyapp`, `moveapp`, pins and index rebuilding. Use `components` to list the extra example files in the test image.

## Accounts and approved programs

The development console starts with full access. Use `setowner NAME` once, then `adduser NAME` for each separate home. Supply test codes when prompted. `users` lists the accounts and `whoami` reports the current user. `lock` keeps running access and `logout` ends it. Neither removes a saved approval. Use `login NAME` to resume. `passwd` changes your own code. The operator can use `passwd NAME` for a forgotten one and `rmuser NAME` to remove an account while keeping its documents. On a disk the accounts survive a restart, which then begins at the locked prompt.

Follow the [permissions example](../../desktop/permissions.md#try-the-current-implementation) for `allow`, `launch`, `permissions`, `revoke`, `replaceapp` and `replacekeep`. Each authorized launch receives just the selected file. The operator can inspect other users' homes. A secondary user starts at the root of their own home.

## Files

The working directory starts at `/`. Paths use forward slashes. A leading slash selects the root. `.` means the current directory and `..` goes up one level. Going above the root, traversing a missing parent or removing the working directory fails. The prompt accepts single or double quotes around a whole literal path. Use double quotes in Slurb code.

| Task | Prompt |
| --- | --- |
| Navigate | `pwd`, `cd PATH`, `mkdir PATH`, `rmdir PATH` |
| Create or inspect | `touch PATH`, `read PATH`, `list [DIRECTORY]` |
| Change files | `copy FROM TO`, `move FROM TO`, `remove PATH` |
| Compare bytes | `compare A B` prints `equal` or `different` |
| Write a line | `echo TEXT > PATH` replaces, `echo TEXT >> PATH` appends. Quote the whole message to include `>`. |
| Write without a newline | `write PATH TEXT` replaces, `append PATH TEXT` appends to an existing file. These prompt forms take the rest of the line literally, including quotes and operators. |

`copy` and `move` refuse to overwrite a file. If the destination is a directory, the new name uses the source basename. Neither traverses a directory tree. `remove` can delete files and empty directories. `rmdir` accepts only empty directories. The prompt also accepts `cp`, `mv`, `rm`, `cmp` and `cat`. `ls` shows plain names.

In a program, `write path "two words";` passes two string arguments. For computed data use `Files.Write(path, text);` for short values or `File.WriteText(path, text);` for longer text. `File.ReadText(path)` returns a string. `Files.Read(path);` sends the contents to the console.

## Results and pipelines

```text
echo TODO z > notes.txt
echo later >> notes.txt
echo TODO a >> notes.txt
list *.txt | where size > 0 | sort size desc
let selected = previous;
let mut bytes = 0;
foreach (f in selected) { bytes += f.Size; }
bytes
mkdir archive
foreach (f in selected) { copy {f.Name} archive; }
compare notes.txt archive/notes.txt
read notes.txt | find TODO | sort | unique > tasks.txt
save sort.slurb 1
read tasks.txt
```

The two loops use the same selection. The first totals 20 bytes and the second copies the selected file. The comparison prints `equal`. A subsequent `source sort.slurb` reads the current contents of `notes.txt` and regenerates `tasks.txt`.

`list` returns immediate children. The last path component may include `*` or `?` when unquoted. A quoted directory name is literal. `where size` accepts `<`, `>` or `=` followed by bytes, `KB` or `MB` in decimal units. Sort by `name` or `size` and append `desc` to reverse the order. Finish with `count` to obtain an integer. Directory rows expose `Name`, `Size` in bytes and `IsDirectory`. Names are relative to the directory listed.

A successful scalar expression or count updates `previous`. A table of at most 32 rows updates it with an immutable snapshot, including the displayed order. A longer table prints a warning and clears `previous`. Capture a table with `let selected = previous;` before evaluating another expression. Changes to the directory leave that snapshot unchanged. Plain `read` and text output go to the console.

A text pipeline starts with `read PATH` or `read {expression}`. A line stage validates UTF-8, splits on LF or CRLF and emits LF after each resulting line. `lines` makes the split explicit. `find TEXT` (also `grep`) performs a case-sensitive literal search. `sort` orders by bytes and accepts `desc`. `unique` removes adjacent duplicates. `count` produces a line count. End with `| save NEW` to require a new file or `> PATH` to allow replacement. A direct redirect without a line stage preserves the input bytes. The destination is written only after all transformations succeed. Use `TextFile` methods when the filter or destination is a computed value.

The saved pipeline uses a `TextFile` object. You can also use one inside a block or function.

```slurb
{
    let input = TextFile("notes.txt");
    input.Find("TODO");
    input.Sort();
    input.Unique();
    input.Replace("tasks.txt");
}
```

`Count()` returns an integer. `Show()` displays the result. `Save(path)` requires a new file. Opening another `TextFile` invalidates the earlier cursor in this prototype. Pipelines are buffered and support the stages above. The shell has no general process pipes or background job control yet.

## Working interactively

- `help` lists file commands, `help slurb` shows language examples and `help all` includes system tools. Try `help list`, `help read`, `help save` or `help backup` after defining the command.
- `history` lists recent single lines. Up and Down or Ctrl-P and Ctrl-N recall them. Tab completes a unique command prefix of at least three letters or a unique path prefix. Backspace edits at the end and Ctrl-U clears the line. Key delivery depends on the terminal.
- An unfinished block, bracket or parenthesis opens the `..` continuation prompt. Use `:cancel` there or Ctrl-C while editing to discard input.
- Ctrl-C also stops a running command and returns to the prompt with the session intact. Anything typed before it is discarded and anything typed after it is kept. A resident service keeps running, and a file replacement or deposit already being committed finishes first. This works in the guest and in the hosted development kernels on a Windows console or a Linux terminal. Through a pipe, Ctrl-C ends a hosted kernel.
- `bindings` shows the retained declarations and values. `reset` clears them and keeps the files, working directory and history. A new function definition replaces the earlier definition of the same name if the new unit succeeds. Pass local values to functions as arguments.
- `save FILE` creates an editable `int Main()` with the current declarations and values. `save FILE N` adds the last N single-line submissions, including any failed commands in that range. Successful standalone declarations already captured are skipped. The shell converts literal file commands and text pipelines to calls, checks the generated source and writes a new file. Saving never runs the selection. It uses current values, so rerunning an increment will increment again. Review the file with `read FILE`.
- `source FILE` runs a trusted Slurb `int Main()` with the shell prelude, working directory and file access. It has its own local variables. Any completed writes or directory changes remain visible, even if a later statement fails. Only run code you trust. Prompt management, formatted directory pipelines and launching programs are outside this script interface.

## Current implementation limits

The [controller](../shell.slurb) and its modules are written in Slurb. Each submission gets a fresh controller. The [session service](../../kernel/core/session.slurb) carries the working directory, history and saved Slurb state across submissions. The [compiler](../../compiler/mvp/compiler.slurb) checks each Slurb unit. A [decoder](decode.slurb) accepts only supported operations from the newly generated freestanding assembly. The [evaluator](evaluate.slurb) runs them in the shell process. The hosted shell never executes machine code supplied by a file.

The REPL supports checked 32-bit integer operations, booleans, strings, ordinary functions, conditionals, loops, simple classes and selected vector operations. It retains `int`, `bool`, `string`, immutable directory snapshots and supported declarations. It saves literal values so a later prompt never repeats an initializer. A compile or evaluation failure preserves the old bindings. The complete native runtime, general object persistence, threads, arbitrary imports and exception handling are outside this experimental evaluator. Use the [application compiler](../../README.md#build-linux-applications) for the wider language profile.

| Resource | Current bound |
| --- | --- |
| Console | 127 printable ASCII bytes per line, 1,152 bytes including line endings per multiline submission, 2 KiB of history |
| Paths | 127 bytes after normalization on v4, 31 on legacy v3 |
| Retained state | 16 KiB encoded, up to 96 scalar bindings and 96 saved directory entries plus one current listing |
| Buffered data | 65,535 input or output bytes and 16,384 lines per text pipeline, 64 KiB of directory records |
| Script and evaluation | 60,000 input bytes for `source`, less than 256 KiB of emitted assembly, 31 nested calls and 64 KiB of temporary value storage. A cell may run as long as it likes; Ctrl-C stops it |

Limits interact. A large script can exhaust the generated code or value budget before reaching the input limit. The console is ASCII. Text processing preserves UTF-8 bytes even when the display substitutes question marks.

The [shared input](../../kernel/tests/repl.in) and [expected transcript](../../kernel/tests/repl.out) exercise the prompt on both hosts and the guest. See the [test recipes](../../kernel/tests/README.md) for the hosted, boot and reboot checks.
