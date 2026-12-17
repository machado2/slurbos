"""Speak SlurbOS announcements locally. No command line or file contains text."""
import argparse
import base64
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from time import monotonic, sleep

HEADER = b"\x1eSLR1"
LIMIT = 220
PIPE = "slurb-reader"


def frames(source):
    """An interrupted frame ends at the next record separator. Never
    speak a partial word, a terminal control code or invalid UTF-8."""
    pending = None
    while True:
        try:
            part = source.read(1)
        except (BrokenPipeError, ConnectionResetError):
            break
        if not part:
            break
        if part == HEADER[:1]:
            pending = bytearray(part)
        elif pending is not None:
            if part == b"\n":
                line, pending = pending, None
                if not line.startswith(HEADER):
                    continue
                try:
                    text = line[len(HEADER):].decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if all(ord(c) >= 32 and not 127 <= ord(c) <= 159 for c in text):
                    yield text
            elif len(pending) < len(HEADER) + LIMIT:
                pending.extend(part)
            else:
                pending = None


def pipe_path(name):
    if not re.fullmatch(r"slurb-reader(?:-[A-Za-z0-9_-]{1,64})?", name):
        raise ValueError("Expected a local slurb-reader pipe name")
    return "\\\\.\\pipe\\" + name


def connect(name, timeout=10):
    """Only connect to a local pipe or Unix domain socket."""
    until = monotonic() + timeout
    while True:
        try:
            if os.name == "nt":
                return open(pipe_path(name), "rb", buffering=0)
            with socket.socket(socket.AF_UNIX) as client:
                client.connect(str(name))
                return client.makefile("rb")
        except OSError:
            if monotonic() >= until:
                raise
            sleep(.2)


class WindowsVoice:
    def __init__(self, test=False):
        system = Path(os.environ["SystemRoot"]) / "Microsoft.NET"
        framework = system / "Framework64/v4.0.30319"
        library = system / "assembly/GAC_MSIL/System.Speech/v4.0_4.0.0.0__31bf3856ad364e35/System.Speech.dll"
        self.test = test
        output = Path(__file__).resolve().parents[2] / "build"
        output.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=output, prefix="speech-")
        exe = Path(self.temp.name) / "Voice.exe"
        subprocess.run([framework / "csc.exe", "/nologo", "/noconfig", "/target:exe",
                        "/r:" + str(framework / "System.dll"), "/r:" + str(library),
                        "/out:" + str(exe), Path(__file__).with_name("Voice.cs")],
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.process = subprocess.Popen(
            [exe, *(["--check"] if test else [])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        if self.process.stdout.readline().strip() != b"ready":
            self.close()
            raise RuntimeError("Local Windows speech service unavailable")

    def say(self, text):
        # Only base64 on stdin. A phrase never becomes executable code,
        # XML, a process argument, a temporary WAV file or a log message.
        self.process.stdin.write(base64.b64encode(text.encode("utf-8")) + b"\n")
        self.process.stdin.flush()
        if self.test and text:
            size = self.process.stdout.readline()
            if not size.strip().isdigit() or int(size) < 256:
                raise RuntimeError("Speech engine produced no audio")

    def close(self):
        if self.process.stdin:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()
        self.temp.cleanup()


class LinuxVoice:
    def __init__(self, test=False):
        self.test = test
        self.process = None
        self.exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not self.exe:
            raise RuntimeError("No local eSpeak voice found")

    def say(self, text):
        self.close()
        if not text:
            return
        command = [self.exe, "-b", "1", "--stdin"]
        data = text.encode("utf-8")
        if self.test:
            sample = subprocess.run(command + ["--stdout"], input=data,
                                    capture_output=True, check=True, timeout=10).stdout
            if not sample.startswith(b"RIFF") or len(sample) < 256:
                raise RuntimeError("Speech engine produced no audio")
        else:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.process.stdin.write(data)
            self.process.stdin.close()

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None


def speaker(test=False):
    return (WindowsVoice if os.name == "nt" else LinuxVoice)(test)


def main():
    ap = argparse.ArgumentParser(description="Read a local SlurbOS voice channel aloud")
    ap.add_argument("--pipe", default=PIPE if os.name == "nt" else None,
                    help="Local VMware pipe name on Windows or path to an AF_UNIX socket on Linux")
    ap.add_argument("--check", action="store_true", help="Synthesize in memory with no playback or VM connection")
    args = ap.parse_args()
    if not args.check and not args.pipe:
        ap.error("Please specify the local socket path with --pipe")
    voice = speaker(test=args.check)
    try:
        if args.check:
            voice.say("Slurb. Ação, João. Save changes.")
            voice.say("")
            print("Local speech synthesis passed in memory.")
        else:
            with connect(args.pipe) as stream:
                print("Connected. Enable speech in the guest with Ctrl+Shift+D then Y.", flush=True)
                for text in frames(stream):
                    voice.say(text)
    finally:
        voice.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Slurb Reader: {error}", file=sys.stderr)
        sys.exit(1)
