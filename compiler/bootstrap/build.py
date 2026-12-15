"""Assemble and link the seed for the current x86-64 host."""
import argparse
import platform
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
OUT = ROOT / "build" / ("windows" if WINDOWS else "linux")
OBJ = ".obj" if WINDOWS else ".o"
EXE = ".exe" if WINDOWS else ""
SEED = OUT / ("slurb" + EXE)
RUNTIME = OUT / ("runtime" + OBJ)
SAMPLE = ROOT / "examples" / "choose.slurb"


def run(*args):
    subprocess.run(args, cwd=OUT, check=True)


def assemble(name, output):
    run("nasm", "-Werror", "-f", "win64" if WINDOWS else "elf64",
        "-I", str(ROOT / "src") + "/", "-o", output, ROOT / "src" / (name + ".asm"))


def import_library(name, exports):
    definition = OUT / (name + ".def")
    definition.write_text(f"LIBRARY {name}.dll\nEXPORTS\n" + "\n".join(exports) + "\n",
                          encoding="ascii")
    run("dlltool", "-m", "i386:x86-64", "-d", definition.name, "-l", name + ".a")


def link(output, objects, shell=False):
    args = ["ld", "-e", "_start", "-o", output, *objects]
    if WINDOWS:
        args.extend(["--subsystem", "console", OUT / "kernel32.a"])
        if shell:
            args.append(OUT / "shell32.a")
    run(*args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="run the conformance suite")
    parser.add_argument("--source", type=Path, default=SAMPLE, help="program to build")
    args = parser.parse_args()
    if sys.platform not in ("win32", "linux") or platform.machine().lower() not in ("amd64", "x86_64"):
        parser.error("use an x86-64 Linux or Windows host")
    OUT.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        import_library("kernel32", [
            "GetCommandLineW", "WideCharToMultiByte", "CreateFileW", "ReadFile",
            "WriteFile", "CloseHandle", "MoveFileExW", "DeleteFileW", "GetCurrentProcessId",
            "GetStdHandle", "ExitProcess", "GetConsoleMode", "SetConsoleMode", "GetLastError",
            "SetConsoleCtrlHandler", "FlushConsoleInputBuffer", "GetCurrentProcess", "GetCurrentThread",
            "DuplicateHandle", "SuspendThread", "ResumeThread", "GetThreadContext", "SetThreadContext",
            "Sleep", "GetEnvironmentVariableW", "GetModuleHandleW", "CreateEventW", "SetEvent",
            "CreateThread", "WaitForSingleObject", "QueryPerformanceCounter", "QueryPerformanceFrequency",
        ])
        import_library("shell32", ["CommandLineToArgvW"])
        # The kernel's screen window.
        import_library("user32", [
            "SetProcessDPIAware", "RegisterClassExW", "LoadCursorW", "AdjustWindowRect",
            "CreateWindowExW", "GetMessageW", "TranslateMessage", "DispatchMessageW", "DefWindowProcW",
            "BeginPaint", "EndPaint", "InvalidateRect", "PostMessageW", "DestroyWindow", "PostQuitMessage",
            "SetCapture", "ReleaseCapture", "GetKeyState",
        ])
        import_library("gdi32", ["SetDIBitsToDevice"])
    compiler_obj = OUT / ("seed" + OBJ)
    assemble("seed", compiler_obj)
    assemble("runtime", RUNTIME)
    link(SEED, [compiler_obj], shell=True)
    obj = OUT / ("program" + OBJ)
    program = OUT / ("program" + EXE)
    source = args.source.resolve()
    run(SEED, "emit", source, obj)
    link(program, [RUNTIME, obj])
    print(f"Built {SEED} and {program}", flush=True)
    if args.test:
        run(sys.executable, ROOT / "tests" / "conformance.py", program, source)


if __name__ == "__main__":
    main()
