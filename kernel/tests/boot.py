"""Boot an isolated VM from a saved ISO and verify its COM1 transcript."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from threading import Timer
from time import monotonic, sleep
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from kernel.image import disk as system_disk

ISO = ROOT / "build/uefi/SlurbOS.iso"
VMX = HERE.parent / "image/SlurbOS.vmx"
MARK = b"SlurbOS kernel\n"
MEMORY = int(re.search(r'memsize = "(\d+)"', VMX.read_text()).group(1))
INPUT = (HERE / "shell.in").read_bytes()
GOLDEN = (HERE / "shell.out").read_bytes()


def run(*args):
    subprocess.run(args, check=True, timeout=45)


def binary(name, subfolder):
    tool = shutil.which(name)
    if tool:
        return tool
    for var in ("ProgramFiles", "ProgramFiles(x86)"):
        path = Path(os.environ.get(var, "")) / subfolder / (name + ".exe")
        if path.is_file():
            return str(path)
    raise FileNotFoundError(name)


def wait_for(log, ending, timeout=10, *, after=0):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if log.exists() and log.stat().st_size > after and log.read_bytes().endswith(ending):
            return
        sleep(0.1)
    raise TimeoutError(f"Expected {ending!r} in {log}")


def transcript(log, expected=GOLDEN):
    data = log.read_bytes().replace(b"\r\n", b"\n")
    prefix, sep, tail = data.partition(MARK)
    if not prefix.endswith(b"SlurbOS loader: UEFI\nExitBootServices OK\n") or sep + tail != expected:
        raise AssertionError(f"Unexpected guest transcript: {data!r}")
    return prefix[prefix.index(b"SlurbOS loader:"):] + sep + tail


def scenario(extra):
    if extra == "offline":
        import offline
        return offline.scenario(True)
    if extra == "repl":
        return (HERE / "repl.in").read_text(encoding="ascii").splitlines(), (HERE / "repl.out").read_bytes()
    if extra:
        commands = ["helx\blo", "q" * 128, "?", *["echo scroll"] * 16, "hello", "halt"]
        expected = (MARK + b"> helx\b \blo\nHello, world!\n> " + b"q" * 127 +
                    b"\nline too long\n> ?\nunknown command\n" +
                    b"> echo scroll\nscroll\n" * 16 + b"> hello\nHello, world!\n> halt\nhalted\n")
    else:
        commands = INPUT.decode("ascii").splitlines()
        expected = GOLDEN
    return commands, expected


def exercise(folder, name, send, capture, extra):
    log = folder / "COM1.log"
    wait_for(log, b"SlurbOS kernel\n> ", 300)
    commands, expected = scenario(extra)
    for index, command in enumerate(commands):
        # Wait for an actual new prompt. A slow interpreter may still be
        # scrolling the framebuffer after accepting the previous command.
        before = log.stat().st_size
        send(command)
        ending = b"halted\n" if index + 1 == len(commands) else b"\n> "
        if extra == "repl" and index + 1 < len(commands):
            ending = (b"\n> ", b"\n.. ")
        wait_for(log, ending, 30, after=before)
    sleep(0.5)
    capture(folder / "screen.png")
    send("hello")
    sleep(0.5)
    capture(folder / "after.png")
    if (folder / "screen.png").read_bytes() != (folder / "after.png").read_bytes():
        raise AssertionError("guest framebuffer changed after halt")
    output = transcript(log, expected)
    (folder / "serial.log").write_bytes(output)
    print(f"{name} passed, {len(expected)} shell bytes. Evidence in {folder}")


PAGING_SLOTS = 4096


def paging_disk(folder):
    """Create a new swap-only primary master. Never open an existing disk."""
    with (folder / "paging-flat.vmdk").open("xb") as file:
        file.write(b"SlurbOS paging disk v1\0")
        file.seek(64)
        file.write(system_disk.swap_marker(1, PAGING_SLOTS))
        sectors = PAGING_SLOTS * 8 + 2048
        file.truncate(sectors * 512)
    with (folder / "paging.vmdk").open("x", encoding="ascii") as file:
        file.write(system_disk.descriptor("paging-flat.vmdk", sectors))


def scratch_disk(folder, vmx, mib=128):
    """Private test media only. Never accept or reuse an existing disk path."""
    sectors = mib * 2048
    with (folder / "scratch-flat.vmdk").open("xb") as file:
        if mib == 16:
            file.write(b"SlurbOS scratch disk v3\0")
        else:
            # Extra sectors are explicitly assigned to encrypted paging.
            first, sectors = system_disk.volume(mib)
            file.write(first)
        file.truncate(sectors * 512)
    with (folder / "scratch.vmdk").open("x", encoding="ascii") as file:
        file.write(system_disk.descriptor("scratch-flat.vmdk", sectors))
    with vmx.open("a", encoding="ascii") as file:
        file.write('\nide0:0.present = "TRUE"\nide0:0.fileName = "scratch.vmdk"\n')


def settle(log, expected, pattern, timeout=30):
    """Wait for the next prompt and match the reply against a pattern."""
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        data = log.read_bytes().replace(b"\r\n", b"\n") if log.exists() else b""
        if data.endswith(b"\n> ") and len(data) > len(data.partition(MARK)[0]) + len(expected):
            reply = data[data.index(MARK) + len(expected):-2].decode("ascii")
            match = re.fullmatch(pattern, reply)
            if not match:
                raise AssertionError(f"Unexpected reply {reply!r}")
            return reply.encode() + b"> ", match
        sleep(0.1)
    raise TimeoutError(f"No reply matching {pattern!r} in {log}")


def disk_session(folder, send, capture, second, smp, mib):
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)
    pages = re.compile(r"(\d+) pages free\n")
    steps = [("cores", f"{smp or 1} online"), ("disk", "ide"), ("pages", pages), ("isolate", "isolation ok"),
             ("waits", "no stalled requests"), ("service", "service recovered")]
    headers = min(4096, mib * 16)
    steps.append(("volume", f"v{3 if mib == 16 else 4} entries {headers // 2} data sectors {mib * 2048 - headers - 1}"))
    # The interrupted digest request is explained across the shell, the
    # channel and the digest process. Accounting covers the processes run.
    steps += [("waits", re.compile(r"shell waited on request (\d+) for \d+ ticks\nrequest \1 waited on the digest "
                                   r"process, generation \d+\nthe digest was terminated before replying\n")),
              ("account", re.compile(r"program 0 runs 1 ticks \d+ pages 5 status -2\n(program [123] runs 1 ticks \d+ "
                                     r"pages 5 status -[12]\n){3}program 4 runs 9 ticks \d+ pages 5 status \d+\n"
                                     r"disk reads \d+ writes \d+ flushes \d+\nscrub checked \d+ damaged 0\n")),
              ("ipcbench", re.compile(r"31 calls each, median TSC direct [1-9]\d* process [1-9]\d* "
                                      r"trace [1-9]\d* probe [1-9]\d*\n")),
              ("ledger", f"ledger recovered at 4 commit steps, balance {1167 if second else 565}"),
              ("deposit 37 1 1", "committed balance 602"),
              ("deposit 37 1 1", "committed balance 602"),
              ("deposit 38 1 1", "request amount conflict"),
              ("balance", f"balance {1167 if second else 602}"), ("run bank", "exit -2"),
              ("run shell", "exit -2"), ("install shell", ""), ("which shell", "disk"),
              ("run shell", "exit -2"), ("rm shell", "")]
    # Processes: a client and a service over channels and two preempted
    # floating-point workers, handle and right checks with a stalled client
    # explained, and two spinners sharing the processor by timer.
    steps += [("tasks", "ping 1 sum 6\nping 2 sum 12\nping 3 sum 18\ntasks ok"),
              ("timers", "timers ok"), ("handles", "sealed\nhandles ok"),
              ("waits", re.compile(r"1 stalled, first process \d program 5 receiving on channel 1\n"
                                   r"wait \d+ job \d+ process \d+ program 5 receive 1 queued 0 age \d+ ticks, "
                                   r"CPU \d+ pages \d+ dispatches \d+\nmatching endpoint held outside the process table\n"
                                   r"shell waited on request [^\n]+\n[^\n]+\n[^\n]+\n")),
              ("waitchain", "wait cycle resolved, all three processes reclaimed"),
              ("waits", re.compile(r"1 stalled, first process 0 program 6 receiving on channel 0\n"
                                   r"(?:wait \d+ job \d+ process \d+ program 6 receive \d+ queued 0 age \d+ ticks, "
                                   r"CPU \d+ pages [1-9]\d* dispatches [1-9]\d*\n){3}cycle to process 0\n"
                                   r"shell waited on request [^\n]+\n[^\n]+\n[^\n]+\n")),
              ("fair", re.compile(r"fair after (\d+) preemptions\n")),
              ("ram", re.compile(r"ram (\d+) MiB free in (\d+) map entries, largest (\d+) MiB\n")),
              ("pages", pages)]
    # The loader refuses malformed executables. A heap grows to its limit,
    # four heaps hold more pages together than the arena has, and a stack
    # grows by faults until it meets its limit. A resident service answers
    # the callers of two jobs through handles they pass it. Two processes
    # that never call the kernel take half the time on two processors.
    steps += [("programs", "hello crash malformed guard digest ping adder spin wave reader keep grow deep "
                           "counter caller transfer memcheck waitcheck bank shell upper iocheck picture paint ticker form compositor formwindow tally layers wincheck sketch studio coffee viewer snapshot keyboard desk slc"),
              ("loader", "loader ok"), ("memcheck", "memory ok"), ("pagecheck", "paging ok"),
              ("vmstat", re.compile(r"4 KiB frames: resident 0 pending 0 shared pool 0 reclaimable 0\n"
                                    r"available \d+ system reserve 64 pressure normal\n"
                                    r"demand fills \d+ decommitted 3 evicted 2 refused \d+\n"
                                    r"compressed 0 saved bytes 0 swap 0/(?:256 writes 4 restored 3|0 writes 0 restored 1) stall ticks \d+\n")),
              ("heap", "heap ok"),
              ("fill", re.compile(r"fill 1812 pages resident of (\d+)\n")),
              ("deep", re.compile(r"deep ok, stack (\d+) pages\n")),
              ("serve", "serving"), ("call 5", "total 5"), ("hello", "Hello, world!"), ("call 7", "total 12"),
              ("stop", "service ended 0"), ("call 1", "no service"),
              ("affinity", "16 threads, 256 resumes, identity and accounting ok"),
              ("queues", re.compile(r"job \d+\n" + "".join(
                  rf"cpu {cpu} dispatches [1-9]\d* migrations \d+ peak [1-9]\d* ticks \d+\n"
                  for cpu in range(smp or 1)))),
              ("swarm", re.compile(rf"(\d+) processes on {smp or 1} online\n")),
              ("pair", re.compile(r"pair (\d+) ticks on (1 cpu|2 cpus|4 cpus|8 cpus), (\d+) given away\n")),
              ("pages", pages)]
    if smp:
        local = 4000 // smp
        steps.append(("bench", re.compile(rf"one cpu (\d+) ticks, {smp} cpus (\d+) ticks, "
                                          rf"remote {4000 - local} local {local}\n")))
    else:
        steps.append(("bench", re.compile(r"one cpu \d+ ticks\n")))
    # An executable installed in a file on the first boot is found on the
    # disk and loaded from it on the second.
    if second:
        steps += [("cat io", "OK"), ("cat io2", "OK"), ("cmp io io2", "equal"),
                  ("rm io", ""), ("rm io2", "")]
        steps += [("cmp assembly output", "equal"), ("rm assembly", ""), ("rm output", "")]
        steps += [("cat copied", "ONETWO"), ("rm copied", ""), ("run demo", "okexit 42"), ("rm demo", ""), ("rm src", ""), ("pages", pages),
                  ("ls docs", "msg"), ("cat docs/msg", "onetwo"), ("rm docs/msg", ""), ("rm docs", ""),
                  ("cat note", "after"), ("rm note", ""), ("cat note", "not found"),
                  ("which hello", "disk"), ("run hello", "Hello, world!"), ("rm hello", ""),
                  ("which ping", "disk"), ("rm ping", ""), ("which ping", "boot"),
                  ("which hello", "boot"), ("run hello", "Hello, world!")]
    else:
        steps += [("write note before", ""), ("cat note", "before"),
                  ("write note after", ""), ("which hello", "boot"), ("install hello", ""),
                  ("which hello", "disk"), ("cat hello", "executable"), ("run hello", "Hello, world!"),
                  ("ls", "ledger\nnote\nhello"), ("install ping", ""), ("which ping", "disk"),
                  ("mkdir docs", ""), ("write docs/msg one", ""), ("append docs/msg two", "")]
        steps += [("write io test", ""), ("run iocheck io", "exit -2"), ("runrw iocheck io", ""),
                  ("cat io", "OK"),
                  ("iostat", re.compile(r"file requests (\d+) retired \1 pending 0 peak [4-9]\d* concurrent dispatches [1-9]\d*\n"
                                        r"active waits 0 timers \d+ sleeps \d+ timeouts \d+\n"
                                        r"last wait process \d+ state \d+ ticks \d+\n"
                                        r"IDE interrupts [1-9]\d* fallback samples \d+ sleeps \d+ timeouts 0\n")),
                  ("write copied obsolete", ""), ("run memcheck docs/msg", "private mapping ok"),
                  ("run transfer docs/msg copied", ""),
                  ("run transfer docs/msg", "exit -2"), ("cat copied", "onetwo"),
                  ("run upper copied", "exit 4"), ("cat copied", "onetwo"),
                  ("runrw upper copied", ""), ("cat copied", "ONETWO"), ("pages", pages)]
        steps += [('write src module App; int Twice(int x) => 2 * x; int Main() { Print("ok"); return Twice(21); }', ""),
                  ("compile src assembly", "compiled"), ("write output empty", ""),
                  ("affinity assembly", "64 file requests retired, 16 threads, 256 resumes, identity and accounting ok"),
                  ("run transfer assembly output", ""), ("cmp assembly output", "equal"),
                  ("build src demo", "built"), ("run demo", "okexit 42"),
                  ("write bad module Issue; int Main() { let n = 1; let n = 2; return n; }", ""),
                  ("build bad demo", "1:43: duplicate local\n1:32: note: previous declaration"),
                  ("write bad module Bad; int Missing(", ""), ("build bad demo", "1:25: expected type"),
                  ("run demo", "okexit 42"), ("rm bad", ""),
                  ("write check module Check; import User.Yield; import User.Reserve; import User.Commit;", ""),
                  ("append check import User.Poke; import User.Peek; int Main() { Yield(); let a = Reserve(1);", ""),
                  ("append check if (Commit(a, 1) != 0) { return 1; } Poke(a, 42); return Peek(a) - 42; }", ""),
                  ("test check", "test passed"), ("rm check", ""),
                  *[(("append wide " if i else "write wide ") + line, "")
                    for i, line in enumerate((HERE / "wide.slurb").read_text().splitlines())],
                  ("test wide", "test passed"), ("rm wide", ""),
                  *[(("append src2 " if i else "write src2 ") + line, "")
                    for i, line in enumerate((HERE / "tickets.slurb").read_text().splitlines())],
                  ("build src2 requests", "built"), ("write io2 old", ""),
                  ("run requests io io2", ""), ("cat io2", "OK"), ("cmp io io2", "equal"),
                  ("ioaccount", re.compile(r"(?:program \d+ requests \d+ read \d+ written \d+ cancelled \d+ "
                                           r"errors \d+ max ticks \d+\n)*external requests 6 "
                                           r"(?:read 6 written 7 cancelled 1|read 7 written 7 cancelled 0) "
                                           r"errors 0 max ticks \d+\n")),
                  ("rm requests", ""), ("rm src2", ""),
                  ("selfhost", "self-host verified"), ("pages", pages)]
    if mib > 16:
        path = "persistent-name-longer-than-thirty-one"
        if second:
            steps += [("cat " + path, "saved"), ("rm " + path, "")]
        else:
            steps += [("write " + path + " saved", "")]
    if second:
        steps += [('read "saved tasks"', "TODO a\nTODO z"), ('remove "saved tasks"', ""),
                  ('echo TODO b >> notes', ""), ('source sort.slurb', ""),
                  ('read "saved tasks"', "TODO a\nTODO b\nTODO z"),
                  ('remove "saved tasks"', ""), ('remove notes', ""), ('remove sort.slurb', ""),
                  ('read old-name', "not found"), ('read "new name"', "renamed"), ('remove "new name"', "")]
    else:
        steps += [('echo TODO z > notes', ""), ('echo other >> notes', ""), ('echo TODO a >> notes', ""),
                  ('cat notes | grep TODO | sort > "saved tasks"', ""), ('save sort.slurb 1', "saved"),
                  ('echo renamed > old-name', ""), ('move old-name "new name"', "")]
    steps += [("hello", "Hello, world!"), ("halt", "halted")]
    expected = MARK + b"> "
    free = 0
    for command, reply in steps:
        send(command)
        expected += (command + "\n").encode()
        if isinstance(reply, re.Pattern):
            text, match = settle(log, expected, reply)
            expected += text
            if command == "bench" and smp and not int(match.group(2)) < int(match.group(1)):
                raise AssertionError(f"{smp} CPUs were not faster: {text!r}")
            if command == "ram" and not 16 <= int(match.group(3)) <= int(match.group(1)) <= MEMORY:
                raise AssertionError(f"implausible physical memory: {text!r}")
            if command == "pages":
                # Every count of free pages is the same, and the pool
                # reaches beyond the arena's 1,008 pages.
                free = free or int(match.group(1))
                if not max(1008, (MEMORY - 256) * 256) < free == int(match.group(1)) <= MEMORY * 256:
                    raise AssertionError(f"unexpected page pool: {text!r}")
            if command == "swarm" and int(match.group(1)) != min(1024, max(32, (free + 16) // 512)):
                raise AssertionError(f"unexpected slot count: {text!r}")
            if command == "fill" and int(match.group(1)) != free:
                raise AssertionError(f"unexpected page pool: {text!r}")
            if command == "deep" and not 2 <= int(match.group(1)) <= 16:
                raise AssertionError(f"the stack did not grow: {text!r}")
            if command == "pair":
                ticks, given = int(match.group(1)), int(match.group(3))
                shared = match.group(2) == f"{smp} cpus" and ticks <= 30 and given > 0
                alone = match.group(2) == "1 cpu" and 38 <= ticks <= 50 and given == 0
                if not (shared if smp else alone):
                    raise AssertionError(f"unexpected processor use: {text!r}")
            continue
        expected += (reply + "\n" if reply else "").encode()
        if command != "halt":
            expected += b"> "
        wait_for(log, expected, 90 if command == "selfhost" else 30 if command.startswith(("save ", "source ")) else 10)
    capture(folder / f"screen-{int(second)}.png")
    (folder / f"boot-{int(second)}.log").write_bytes(transcript(log, expected))


def paging_session(folder, send):
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)
    for command in ("disk", "pages", "swap", "swap 256", "memcheck", "pagecheck", "vmstat",
                    "swap 0", "pagecheck", "swap 4097", "swap 4096", "pagecheck", "pages", "halt"):
        send(command)
    wait_for(log, b"halted\n", 30)
    out = log.read_bytes().replace(b"\r", b"")
    counts = re.findall(rb"(\d+) pages free\n", out)
    if (len(counts) != 2 or counts[0] != counts[1] or b"> disk\nram\n" not in out or
            b"> memcheck\nmemory ok\n> pagecheck\npaging ok\n" not in out or
            b"resident 0 pending 0 shared pool 0 reclaimable 0" not in out or
            b"swap 4096/4096 pages enabled" not in out or b"swap 256/4096 pages enabled" not in out or
            b"swap 0/4096 pages enabled" not in out or b"invalid swap size" not in out or
            out.count(b"paging ok") != 3 or b"compressed 0 saved bytes 0 swap 0/256 writes 4 restored 3 " not in out):
        raise AssertionError(out)
    (folder / "paging.log").write_bytes(out)


def interrupt_session(folder, send, press, capture, smp):
    """Press Ctrl+C during every kind of work, on one or several processors."""
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def ask(command, expected=None, timeout=30):
        before = log.stat().st_size
        send(command)
        wait_for(log, b"\n> ", timeout, after=before + len(command))
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        body = reply.removeprefix(command + "\n").removesuffix("> ")
        if expected is not None and body != (expected + "\n" if expected else ""):
            raise AssertionError(f"{command}: {body!r}")
        return body

    def race(command, wanted=3):
        """Stop a command that lasts a fraction of a second. Each key takes
        about as long to arrive, so press both almost at once. Wait longer
        after a key that came before Enter, less after one that came too
        late, and count only those that hit the command while it ran."""
        hits = 0
        lead = 0.1
        for attempt in range(40):
            before = log.stat().st_size
            for pos in range(0, len(command), 12):
                send(command[pos:pos+12], enter=False)
            # A negative lead holds back Enter instead.
            enter = Timer(max(0, -lead), send, ("",))
            enter.start()
            sleep(max(0, lead))
            press()
            enter.join()
            sleep(0.3)
            wait_for(log, b"\n> ", 10, after=before)
            reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
            if reply.count("^C\n") != 1:
                raise AssertionError(f"{command}: {reply!r}")
            if reply == command + "\n^C\n> ":
                hits += 1
            elif reply.startswith(command + "^C"):
                lead += 0.02
            else:
                lead -= 0.02
            ask("pages", free.rstrip("\n"))
            if hits == wanted:
                return attempt + 1
        raise AssertionError(f"{command} was interrupted only {hits} times")

    def stop(command, delay=0.0, typed="", exact=True):
        before = log.stat().st_size
        send(command)
        if typed:
            send(typed)
        sleep(delay)
        press()
        pressed = monotonic()
        wait_for(log, b"^C\n> ", 10, after=before)
        taken = monotonic() - pressed
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        # Nothing but the echo of the key may follow the command.
        if exact and reply != command + "\n^C\n> ":
            raise AssertionError(f"{command}: {reply!r}")
        if not exact and not (reply.startswith(command + "\n") and reply.count("^C\n> ") == 1):
            raise AssertionError(f"{command}: {reply!r}")
        return taken

    ask("cores", f"{smp or 1} online")
    free = ask("pages")
    ask("write src module Nap; import User.Sleep; int Main() { while (true) { Sleep(1000); } return 0; }", "")
    ask("build src nap", "built")
    ask("write src module Hush; import User.Channel; import User.ReceiveFor;", "")
    ask("append src int Main() { let c = Channel(); while (true) { ReceiveFor(c, 1000); } return 0; }", "")
    ask("build src hush", "built")
    ask("write src module Churn; import User.CopyFile; int Main() { while (true) { CopyFile(2, 3); } return 0; }", "")
    ask("build src churn", "built")
    ask("write one first", "")
    ask("write two second", "")
    ask("install slc", "")
    slowest = 0
    for round in range(3):
        # A loop that never calls the kernel, a sleeper, a receiver and a
        # program with a file request almost always in flight.
        for command in ("run spin", "run nap", "run hush", "run churn one two"):
            slowest = max(slowest, stop(command))
        ask("cat two", "first")
        ask("hello", "Hello, world!")
        ask("pages", free.rstrip("\n"))
    # The compiler, both compilers and the linker, and a copy in the kernel.
    for delay in (0, 1, 2.5, 4):
        stop("selfhost", delay, exact=False)
    stop("copy slc twin", exact=False)
    ask("pages", free.rstrip("\n"))
    # Typeahead before the key is lost. Without the key it is kept.
    stop("run nap", typed="echo lost")
    before = log.stat().st_size
    send("fair")
    send("echo kept")
    wait_for(log, b"> echo kept\nkept\n> ", 10, after=before)
    # A resident service outlives the commands stopped around it.
    ask("serve", "serving")
    ask("call 5", "total 5")
    stop("run spin")
    stop("run nap")
    ask("call 7", "total 12")
    ask("stop", "service ended 0")
    # Many processes on every processor, stopped while the workers run them.
    tries = {command: race(command) for command in ("pair", "fair", "swarm", "affinity src", "bench")}
    # A cell being evaluated costs only itself.
    ask("let n = 4")
    tries["cell"] = race("while (true) { }")
    ask("n", "4")
    capture(folder / "screen.png")
    ask("swarm", timeout=60)
    ask("selfhost", "self-host verified", 90)
    ask("pages", free.rstrip("\n"))
    send("halt")
    wait_for(log, b"halted\n", 10)
    (folder / "interrupt.log").write_bytes(log.read_bytes().replace(b"\r\n", b"\n"))
    print(f"VMware Ctrl+C checks passed on {smp or 1} CPU, slowest prompt {slowest:.1f} s, attempts {tries}. Evidence in {folder}")


def screen_session(folder, send, press, capture):
    """Show the test picture on the real framebuffer, compare a screenshot
    with it pixel for pixel, stop it with Ctrl+C, and check that the console
    returns; then let a second run end by itself."""
    import screen
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def ask(command, expected):
        before = log.stat().st_size
        send(command)
        wait_for(log, b"\n> ", 30, after=before + len(command))
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        if reply != command + "\n" + expected + "> ":
            raise AssertionError(f"{command}: {reply!r}")

    def shown(name, timeout=30):
        """Seconds until the screenshot is the picture, framed in black."""
        started = monotonic()
        while True:
            capture(folder / name)
            width, height, pixels = screen.read_png(folder / name)
            inner, border = screen.centred(width, height, pixels)
            wrong = screen.mismatches(inner)
            if not wrong and border:
                return monotonic() - started, width, height
            if monotonic() - started > timeout:
                raise AssertionError(f"{name}: {len(wrong)} pixels differ, frame black {border}")
            sleep(0.2)

    def console(name):
        capture(folder / name)
        width, height, pixels = screen.read_png(folder / name)
        inner, _ = screen.centred(width, height, pixels)
        if len(screen.mismatches(inner)) < len(inner) // 2 or 0x131613 not in pixels:
            raise AssertionError(f"{name}: the console did not come back")

    frame = f"last frame {screen.expected():08x}\n"
    ask("screen", "no frame shown\n")
    before = log.stat().st_size
    send("run picture")
    took, width, height = shown("picture.png")
    press()
    wait_for(log, b"^C\n> ", 10, after=before)
    reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
    if reply != "run picture\n^C\n> ":
        raise AssertionError(f"run picture: {reply!r}")
    ask("screen", frame)
    console("stopped.png")
    before = log.stat().st_size
    send("run picture")
    shown("again.png")
    started = monotonic()
    wait_for(log, b"\n> ", 60, after=before)
    lasted = monotonic() - started
    ask("screen", frame)
    console("ended.png")
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware screen passed: {width}x{height} display, picture after {took:.1f} s, "
          f"second run ended {lasted:.1f} s after its picture. Evidence in {folder}")


VNC_PORT = 5973


def paint_session(folder, send, press, capture):
    """Paint with the pointer through VMware's VNC server while the ticker
    runs beside the paint program. Compare the screenshot with the model,
    see the ticker's bar move, then quit with a key."""
    import paint
    import screen
    from vnc import Vnc
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def ask(command, expected):
        before = log.stat().st_size
        send(command)
        wait_for(log, b"\n> ", 30, after=before + len(command))
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        if reply != command + "\n" + expected + "> ":
            raise AssertionError(f"{command}: {reply!r}")

    def shown(name, want, timeout=30):
        """Seconds until the screenshot shows want below the bar."""
        started = monotonic()
        while True:
            capture(folder / name)
            width, height, pixels = screen.read_png(folder / name)
            inner, _ = screen.centred(width, height, pixels)
            wrong = [i for i in range(paint.TOP * screen.WIDTH, len(inner)) if inner[i] != want[i]]
            if not wrong:
                return monotonic() - started, inner
            if monotonic() - started > timeout:
                x, y = wrong[0] % screen.WIDTH, wrong[0] // screen.WIDTH
                raise AssertionError(f"{name}: {len(wrong)} pixels differ, first at {x},{y}: "
                                     f"{inner[wrong[0]]:06x} for {want[wrong[0]]:06x}")
            sleep(0.2)

    before = log.stat().st_size
    send("paint")
    model = paint.Paint()
    shown("start.png", model.frame())
    viewer = Vnc(VNC_PORT)
    try:
        # The first position only tells VMware where the pointer is.
        viewer.pointer(511, 383)
        sleep(0.3)
        viewer.pointer(512, 384)
        sleep(0.3)
        started = monotonic()
        for kind, *values in paint.EVENTS:
            if kind == "p":
                viewer.pointer(*values)
                model.pointer(*values)
            else:
                viewer.key(values[0])
                model.key(values[0])
            sleep(0.15)
        took, first = shown("painted.png", model.frame())
        followed = monotonic() - started
        # The ticker keeps moving the bar while paint waits for input.
        bars = {tuple(first[:paint.TOP * screen.WIDTH])}
        for i in range(4):
            capture(folder / f"bar{i}.png")
            width, height, pixels = screen.read_png(folder / f"bar{i}.png")
            bars.add(tuple(screen.centred(width, height, pixels)[0][:paint.TOP * screen.WIDTH]))
        if len(bars) < 3:
            raise AssertionError("the ticker's bar did not move")
        viewer.key(ord("q"))
    finally:
        viewer.close()
    wait_for(log, b"\n> ", 30, after=before)
    reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
    if reply != "paint\npaint 0, ticker kept running\n> ":
        raise AssertionError(f"paint: {reply!r}")
    ask("screen", f"last frame {paint.expected():08x}\n")
    send("pointer")
    wait_for(log, b"absolute\n> ", 10)
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware paint passed: {len(paint.EVENTS)} events through VNC shown within "
          f"{followed:.1f} s while the ticker ran. Evidence in {folder}")


def form_session(folder, send, press, capture):
    """Fill in the toolkit's form through VMware's VNC server, once with
    the pointer and once with the keyboard alone. Compare the screenshot
    with the model before the last event, then the printed order and the
    hash of the last frame."""
    import form
    import screen
    from vnc import Vnc
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def shown(name, want, timeout=30):
        started = monotonic()
        while True:
            capture(folder / name)
            width, height, pixels = screen.read_png(folder / name)
            inner, _ = screen.centred(width, height, pixels)
            wrong = [i for i in range(len(inner)) if inner[i] != want[i]]
            if not wrong:
                return monotonic() - started
            if monotonic() - started > timeout:
                x, y = wrong[0] % screen.WIDTH, wrong[0] // screen.WIDTH
                raise AssertionError(f"{name}: {len(wrong)} pixels differ, first at {x},{y}: "
                                     f"{inner[wrong[0]]:06x} for {want[wrong[0]]:06x}")
            sleep(0.2)

    viewer = Vnc(VNC_PORT)
    try:
        for session in ("mouse", "keyboard"):
            events = form.SESSIONS[session]
            result, digest = form.expected(events)
            before = log.stat().st_size
            send("run form")
            model = form.Form()
            # VMware learns where the pointer is from the first position.
            viewer.pointer(511, 383)
            sleep(0.3)
            viewer.pointer(512, 384)
            shown(f"{session}-start.png", model.frame())
            started = monotonic()
            for i, (kind, *values) in enumerate(events):
                if i == len(events) - 1:
                    shown(f"{session}-filled.png", model.frame())
                    filled = monotonic() - started
                if kind == "p":
                    viewer.pointer(*values)
                else:
                    viewer.press(values[0])
                model.event(kind, *values)
                sleep(0.15)
            wait_for(log, b"\n> ", 30, after=before + 9)
            reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
            if reply != "run form\n" + result + "> ":
                raise AssertionError(f"form by {session}: {reply!r}")
            before = log.stat().st_size
            send("screen")
            wait_for(log, b"\n> ", 30, after=before + 7)
            reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
            if reply != f"screen\nlast frame {digest:08x}\n> ":
                raise AssertionError(f"screen after {session}: {reply!r}")
            print(f"VMware form by {session}: {len(events)} events shown within {filled:.1f} s, {result.strip()}")
    finally:
        viewer.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware form passed. Evidence in {folder}")


def studio_session(folder, send, capture, permissions=False):
    """Exercise the linked class-based app through real guest input."""
    import clients
    import screen
    from vnc import Vnc
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def result(before, suffix=b"\n> "):
        deadline = monotonic() + 45
        while monotonic() < deadline:
            reply = log.read_bytes()[before:].replace(b"\r\n", b"\n")
            if reply.endswith(suffix):
                return reply.decode("ascii")
            if reply.endswith(b"\n> "):
                break
            sleep(0.1)
        capture(folder / "studio-failure.png")
        raise AssertionError(f"{folder}: expected {suffix!r}, received {reply!r}")

    def command(text):
        before = log.stat().st_size
        send(text)
        return result(before)

    def image(name):
        path = folder / f"studio-{name}.png"
        capture(path)
        return screen.centred(*screen.read_png(path))[0]

    def sample(name, x, y, value):
        deadline = monotonic() + 25
        while True:
            pixels = image(name)
            if pixels[y * 1024 + x] == value:
                return pixels
            if monotonic() > deadline:
                raise AssertionError(f"{folder}: {name} pixel {x},{y} is {pixels[y*1024+x]:06x}, "
                                     f"expected {value:06x}")
            sleep(0.25)

    def document_title(name, label, dirty=False):
        from windows import Canvas
        # Check the unsaved marker and the full old width so leftover
        # letters from the previous name fail too.
        viewer.pointer(320, 40, 0)  # keep the cursor off the measured letters
        expected = Canvas(224, 16, 0x3060a0)
        expected.write(0, 0, ("* " if dirty else "") + "Slurb Draw - " + label, 0xffffff)
        deadline = monotonic() + 10
        while True:
            pixels = image(name)
            title = [pixel for row in range(36, 52)
                      for pixel in pixels[row * 1024 + 19:row * 1024 + 243]]
            if title == expected.pixels:
                return
            if monotonic() > deadline:
                raise AssertionError(f"{folder}: expected {label} in title after {name}")
            sleep(0.25)

    def click(x, y):
        for point in ((x, y, 0), (x, y, 1), (x, y, 0), (110, 40, 0)):
            viewer.pointer(*point)
            sleep(0.18)

    if permissions:
        def expect(text, body=""):
            actual = command(text)
            assert actual == text + "\n" + body + "> ", (text, actual)

        free = command("pages")
        for text in ("mkdir art", "touch art/page", "touch other", "install studio"):
            expect(text)
        expect("allow edit studio art", "edit access for this session\n")
        expect("permissions", "studio edit art/ [session]\n")
        expect("launch edit studio other", "access denied\n")
        expect("cp studio art/copy")
        expect("launch edit art/copy art/page", "access denied\n")
        expect("mv studio pad")
        expect("permissions", "pad edit art/ [session]\n")
        viewer = Vnc(VNC_PORT)
        try:
            before = log.stat().st_size
            send("launch edit pad art/page")
            result(before, b"studio ready\n")
            sample("grant-empty", 556, 380, 0xffffff)
            click(556, 380)
            sample("grant-mark", 556, 380, 0x183242)
            viewer.control("s")
            result(before, b"studio saved drawing\n")
            document_title("grant-saved", "Drawing.sdraw")
            viewer.control("w")
            assert result(before).endswith("studio saved drawing\n> ")
            assert command("pages") == free
            expect("revoke pad art", "access revoked\n")
            expect("launch edit pad art/page", "access denied\n")
            expect("allow read pad art/page", "read access for this session\n")
            expect("launch edit pad art/page", "access denied\n")
            before = log.stat().st_size
            send("launch read pad art/page")
            result(before, b"studio ready\n")
            sample("grant-reopened", 556, 380, 0x183242)
            viewer.control("s")
            viewer.control("w")
            assert result(before).endswith("studio opened drawing\nstudio ready\n> ")
            assert command("pages") == free
            expect("rm pad")
            expect("mv art/copy pad")
            expect("launch read pad art/page", "access denied\n")
            expect("permissions", "<removed> read art/page [stale]\n")
            expect("revoke all", "grants revoked\n")
            expect("permissions", "no grants\n")

            # The console operator provisions two fresh session users.
            # The same installation and relative name must not share
            # grants, document contents or private homes.
            def identify(text, code, outcome):
                mark = log.stat().st_size
                send(text)
                result(mark, b"Code: ")
                send(code)
                if not text.startswith("login "):
                    result(mark, b"Repeat code: ")
                    send(code)
                actual = result(mark)
                assert actual.endswith(outcome + "\n> ") and code not in actual, actual

            def toolbar(name, large):
                from hashlib import sha256
                # Reference pixels cover the app icon, title, tool icons
                # and spacing, independent of ink, cursor or save status.
                expected = ("1ea24cf0795ab99f3dcd8c4d0051aabb60fe0959f16c53f268298e5ed462084b" if large else
                            "17d5c752413c06922dc30c316f6ab8dccbb21d1f5c67ebea749d27640d2d29bf")
                deadline = monotonic() + 20
                while True:
                    pixels = image(name)
                    actual = sha256(b"".join(pixels[1024*y+x].to_bytes(3, "big")
                                             for y in range(58, 315) for x in range(19, 181))).hexdigest()
                    if actual == expected:
                        return
                    if monotonic() > deadline:
                        raise AssertionError((name, actual, expected))
                    sleep(.25)

            expect("mkdir Apps")
            expect("mv pad Apps")
            identify("setowner op", "7251", "session operator enabled")
            identify("adduser ana", "1011", "local session account added")
            identify("adduser bia", "3421", "local session account added")
            expect("lock", "locked\n")
            identify("login ana", "1011", "signed in as ana")
            expect("mkdir art")
            expect("touch art/page")
            expect("allow edit /Apps/pad art", "edit access for this session\n")
            before = log.stat().st_size
            send("launch edit /Apps/pad art/page")
            result(before, b"studio ready\n")
            sample("ana-empty", 556, 380, 0xffffff)
            click(556, 380)
            sample("ana-ink", 556, 380, 0x183242)
            viewer.control("s")
            result(before, b"studio saved drawing\n")
            document_title("ana-saved", "Drawing.sdraw")
            for _ in range(4):
                viewer.control("I", shift=True)
                sleep(.2)
            toolbar("ana-large", True)
            viewer.control("w")
            assert result(before).endswith("studio saved drawing\n> ")
            expect("lock", "locked\n")
            identify("login bia", "1011", "sign-in failed")
            identify("login bia", "3421", "signed in as bia")
            expect("mkdir art")
            expect("touch art/page")
            expect("permissions", "no grants\n")
            expect("launch edit /Apps/pad art/page", "access denied\n")
            expect("cat ../ana/art/page", "invalid path or file kind\n")
            expect("allow read /Apps/pad art/page", "read access for this session\n")
            before = log.stat().st_size
            send("launch read /Apps/pad art/page")
            result(before, b"studio ready\n")
            sample("bia-empty", 556, 380, 0xffffff)
            toolbar("bia-normal", False)
            viewer.control("w")
            assert result(before).endswith("studio ready\n> ")
            expect("logout", "signed out\n")
            identify("login ana", "1011", "signed in as ana")
            before = log.stat().st_size
            send("launch edit /Apps/pad art/page")
            result(before, b"studio ready\n")
            toolbar("ana-private-size", True)
            viewer.control("I", shift=True)
            toolbar("ana-reset", False)
            sample("ana-reopened", 556, 380, 0x183242)
            viewer.control("w")
            assert result(before).endswith("studio ready\n> ")
            expect("logout", "signed out\n")
            identify("login ana", "1011", "signed in as ana")
            expect("permissions", "Apps/pad edit Users/ana/art/ [session]\n")
            expect("revoke all", "grants revoked\n")
            expect("logout", "signed out\n")
            identify("login ana", "1011", "signed in as ana")
            expect("launch edit /Apps/pad art/page", "access denied\n")
            assert command("pages") == free
        finally:
            viewer.close()
        send("halt")
        wait_for(log, b"halted\n", 10)
        print(f"VMware installed Draw, private settings, two users, folder grant, save worker, read-only reopen, revoke and stale grant passed. Evidence in {folder}")
        return

    assert command("touch page") == "touch page\n> "
    assert command("touch empty") == "touch empty\n> "
    assert command("runrw iocheck empty") == "runrw iocheck empty\n> "
    assert command("cat empty") == "cat empty\nOK\n> "
    assert command("touch output") == "touch output\n> "
    assert command("touch copy") == "touch copy\n> "
    assert command("touch backup") == "touch backup\n> "
    for invalid in ("studio page page", "studio page empty", "studio page missing", "studio page copy extra",
                    "studio page copy page", "studio page copy copy", "studio page copy empty"):
        assert command(invalid) == invalid + "\ninvalid file grant\n> "
    free = command("pages")
    viewer = Vnc(VNC_PORT)
    try:
        for reopen in (False, True):
            before = log.stat().st_size
            launch = "studio page copy backup" if reopen else "studio page output"
            send(launch)
            reply = result(before, b"studio ready\n")
            assert reply == launch + "\n" + ("studio opened drawing\n" if reopen else "") + "studio ready\n", reply
            viewer.pointer(514, 382)
            sleep(0.25)
            viewer.pointer(110, 40)
            sleep(0.3)
            if not reopen:
                clients.check(sample("new", 556, 380, 0xffffff), "export")
                for _ in range(4):
                    viewer.control("I", shift=True)
                    sleep(.18)
                for name, target in (("enlarged", "export200"), ("normal", "export")):
                    if name == "normal":
                        viewer.control("I", shift=True)
                    deadline = monotonic() + 30
                    while True:
                        try:
                            clients.check(image(name), target)
                            break
                        except AssertionError:
                            if monotonic() > deadline or log.read_bytes().endswith(b"> "):
                                raise
                            sleep(.25)
                viewer.press(ord("l"))
                for point in ((416, 310, 0), (416, 310, 1), (696, 450, 1), (696, 450, 0)):
                    viewer.pointer(*point)
                    sleep(0.18)
                sample("line", 556, 380, 0x183242)
                viewer.control("z")
                sample("undo", 556, 380, 0xffffff)
                viewer.control("y")
                sample("redo", 556, 380, 0x183242)
                # A pending close must be cancellable from the keyboard.
                viewer.control("w")
                sample("close", 400, 300, 0xa9afb4)
                viewer.press(27)
                sample("cancelled", 556, 380, 0x183242)

                # A second window is a scratch page. It shares a process
                # but must never inherit any grants from the first page.
                click(662, 84)  # New
                sample("scratch", 556, 380, 0xffffff)
                viewer.control("k")
                sample("original", 556, 380, 0x183242)
                viewer.control("k")
                sample("returned", 556, 380, 0xffffff)
                click(556, 380)
                sample("pencil", 556, 380, 0x183242)
                viewer.control("s")
                viewer.control("e")
                viewer.control("z")
                sample("scratch-undo", 556, 380, 0xffffff)
                viewer.control("w")
                sample("resumed", 556, 380, 0x183242)
                assert b"studio saved" not in log.read_bytes()[before:]
                assert b"studio exported" not in log.read_bytes()[before:]

                # Zoom expands the page across a former patch of desktop.
                viewer.press(ord("+"))
                sample("zoom", 245, 270, 0xffffff)
                viewer.press(ord("0"))
                sample("actual", 556, 380, 0x183242)
                viewer.press(ord("e"))
                click(556, 380)
                sample("erase", 556, 380, 0xffffff)
                viewer.control("z")
                sample("restored", 556, 380, 0x183242)
                exporting = monotonic()
                viewer.control("e")
                result(before, b"studio exported png\n")
                print(f"Guest PNG returned after {monotonic() - exporting:.2f} s")
                sleep(0.35)
                image("exported")
                saving = monotonic()
                viewer.control("s")
                result(before, b"studio saved drawing\n")
                print(f"Guest save returned after {monotonic() - saving:.2f} s")
                sleep(0.4)
                image("saved")
            else:
                sample("reopened", 556, 380, 0x183242)
                viewer.control("e")
                result(before, b"studio exported png\n")
                sleep(0.3)
                # Copy uses only the explicitly supplied alternate. Cancel
                # once, then accept and edit the copy in the same window.
                click(744, 85)
                sample("copy-dialog", 400, 300, 0xa9afb4)
                viewer.press(27)
                sample("copy-cancelled", 556, 380, 0x183242)
                document_title("original-title", "Drawing.sdraw")
                assert b"studio saved" not in log.read_bytes()[before:]
                click(744, 85)
                sample("copy-retry", 400, 300, 0xa9afb4)
                viewer.press(13)
                result(before, b"studio saved copy\n")
                sample("copy", 556, 380, 0x183242)
                document_title("copy-title", "Copy.sdraw")
                click(516, 453)
                sample("copy-edited", 516, 453, 0x183242)
                document_title("dirty-title", "Copy.sdraw", dirty=True)
                viewer.control("s")
                result(before, b"studio saved drawing\n")
                document_title("saved-title", "Copy.sdraw")
                sleep(0.35)
            viewer.control("w")
            reply = result(before)
            assert reply.endswith("windows 0, studio 0\n> "), reply
            if not reopen:
                assert command("cp page proof") == "cp page proof\n> "
                assert command("studio page output") == "studio page output\ninvalid file grant\n> "
                assert command("cmp copy output") == "cmp copy output\ndifferent\n> "
            else:
                assert command("cmp copy output") == "cmp copy output\nequal\n> "
                assert command("cmp backup proof") == "cmp backup proof\ndifferent\n> "
            assert command("cmp page proof") == "cmp page proof\nequal\n> "
            assert command("pages") == free
        before = log.stat().st_size
        send("studio backup")
        result(before, b"studio ready\n")
        sample("copy-reopened", 516, 453, 0x183242)
        sample("copy-line", 556, 380, 0x183242)
        viewer.control("w")
        assert result(before).endswith("windows 0, studio 0\n> ")
        assert command("pages") == free

        # Exercise the same controls and version 2 file on the guest.
        # The center of the drawing moves when the layer panel docks.
        assert command("touch layers") == "touch layers\n> "
        assert command("touch merged") == "touch merged\n> "
        assert command("touch alpha") == "touch alpha\n> "
        for opened in (False, True):
            before = log.stat().st_size
            send("studio layers alpha" if opened else "studio layers merged")
            response = result(before, b"studio ready\n")
            assert ("studio opened drawing\n" in response) == opened, response
            viewer.control("L", shift=True)
            sleep(.5)
            if not opened:
                click(880, 142)  # Add above Background
                document_title("layer-added", "Drawing.sdraw", dirty=True)
                click(469, 400)
                sample("layer-ink", 469, 400, 0x183242)
                # Move a captured thumb, preview the result, then cancel
                # without closing Layers. A second drag commits one edit.
                for discard in (True, False):
                    for x, buttons in ((989, 0), (989, 1), (760, 1)):
                        viewer.pointer(x, 622, buttons)
                        sleep(.18)
                    sample("layer-clear-preview", 469, 400, 0xffffff)
                    viewer.pointer(875, 622, 1)
                    sample("layer-half-preview", 469, 400, 0x8b98a0)
                    if discard:
                        viewer.press(27)
                        sample("layer-cancel-preview", 469, 400, 0x183242)
                    viewer.pointer(875, 622, 0)
                    sleep(.25)
                    if not discard:
                        sample("layer-half", 469, 400, 0x8b98a0)
                        viewer.control("z")
                    sample("layer-drag-reset", 469, 400, 0x183242)
                click(867, 658)  # 95% over white paper
            sample("layer-reopened" if opened else "layer-opacity", 469, 400, 0x243d4c)
            click(767, 193)  # the eye on the top layer
            sample("layer-hidden", 469, 400, 0xffffff)
            viewer.control("z")
            sample("layer-visible", 469, 400, 0x243d4c)
            if not opened:
                viewer.control("s")
                result(before, b"studio saved drawing\n")
                viewer.control("e")
                result(before, b"studio exported png\n")
            else:
                click(767, 245)  # remove white paper from the export
                document_title("layer-alpha", "Drawing.sdraw", dirty=True)
                viewer.control("e")
                result(before, b"studio exported png\n")
                viewer.control("z")
            document_title("layer-clean", "Drawing.sdraw")
            viewer.control("w")
            assert result(before).endswith("windows 0, studio 0\n> ")
            assert command("pages") == free
        assert command("cmp layers merged") == "cmp layers merged\ndifferent\n> "
        assert command("cmp merged alpha") == "cmp merged alpha\ndifferent\n> "

        # Five 640 x 432 layers exceed the single shared-block limit.
        # Undo immediately after submitting the save. On completion the
        # live page must stay dirty. Redo returns to the saved revision.
        for opened in (False, True):
            before = log.stat().st_size
            send("studio layers")
            result(before, b"studio ready\n")
            viewer.control("L", shift=True)
            sleep(.45)
            if not opened:
                for _ in range(3):
                    click(880, 142)
                click(529, 425)
                sample("multi-block-ink", 529, 425, 0x183242)
                viewer.control("s")
                viewer.control("z")
                sample("multi-block-undo", 529, 425, 0xffffff)
                result(before, b"studio saved drawing\n")
                document_title("multi-block-dirty", "Drawing.sdraw", dirty=True)
                viewer.control("y")
            sample("multi-block-reopened" if opened else "multi-block-redo", 529, 425, 0x183242)
            document_title("multi-block-clean", "Drawing.sdraw")
            viewer.control("w")
            assert result(before).endswith("windows 0, studio 0\n> ")
            assert command("pages") == free
    finally:
        viewer.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware multi-window drawing, canceled close, zoom, undo, redo, layered snapshots, PNG export, Save As and reopen passed. Evidence in {folder}")


def draw_session(folder, send, capture):
    """Draw, switch focus, crash a neighbor, save and reopen in one guest."""
    import sketch
    import screen
    import windows
    from vnc import Vnc
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def command(text, output=""):
        before = log.stat().st_size
        send(text)
        wait_for(log, b"\n> ", 30, after=before + len(text))
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        if reply != f"{text}\n{output}> ":
            raise AssertionError(f"{text} returned {reply!r}")

    def shown(name, want):
        deadline = monotonic() + 30
        while True:
            path = folder / f"draw-{name}.png"
            capture(path)
            width, height, pixels = screen.read_png(path)
            inner, _ = screen.centred(width, height, pixels)
            wrong = [i for i in range(len(inner)) if inner[i] != want[i]]
            if not wrong:
                return
            if monotonic() > deadline:
                at = wrong[0]
                raise AssertionError(f"{path.name} differs at {at % screen.WIDTH},{at // screen.WIDTH} "
                                     f"({inner[at]:06x}, expected {want[at]:06x}), {len(wrong)} pixels")
            sleep(0.2)

    command("touch page")
    command("touch temp")
    viewer = Vnc(VNC_PORT)

    def events(sequence):
        for kind, *args in sequence:
            if kind == "p":
                viewer.pointer(*args)
            elif args[0] == windows.SWITCH:
                viewer.control("k")
            else:
                viewer.press(args[0])
            sleep(0.15)

    try:
        for reopen in (False, True):
            before = log.stat().st_size
            send("draw page temp")
            viewer.pointer(511, 383)
            sleep(0.3)
            viewer.pointer(512, 384)
            initial = windows.Compositor()
            initial.windows[0] = windows.Window(sketch.Sketch(sketch.ink() if reopen else set()), 80, 80)
            shown("load" if reopen else "new", initial.frame())
            events(sketch.FOCUS)
            if not reopen:
                events(windows.keys("l") + sketch.STROKE)
                shown("line", sketch.reference(sketch.ink(), "Line", "Unsaved", True, (541, 415)))
                events(sketch.CRASH)
                shown("crash", sketch.reference(sketch.ink(), "Line", "Unsaved"))
                events(windows.keys("s"))
                shown("saved", sketch.reference(sketch.ink(), "Line", "Saved"))
            else:
                shown("reopened", sketch.reference(sketch.ink(), neighbor=True, pointer=(142, 91)))
            events(windows.click(749, 93))
            if reopen:
                events(windows.click(689, 333))
            wait_for(log, b"\n> ", 30, after=before + 15)
            reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
            status = "0" if reopen else r"-\d+"
            action = "opened" if reopen else "saved"
            if not re.fullmatch(rf"draw page temp\n{action} drawing\nwindows 0, draw 0, tally {status}\n> ", reply):
                raise AssertionError(reply)
            command("cmp page temp", "equal\n")
    finally:
        viewer.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware drawing, crash recovery, save and reopen passed. Evidence in {folder}")


def windows_session(folder, send, press, capture):
    """The form and the tally in the compositor's windows through VMware's
    VNC server: focus follows clicks and keys reach only the focused
    window, the tally crashes and the form goes on, and its close box
    ends it and the compositor. A crash reaches the compositor after the
    click, so the screenshot is checked before the next keys."""
    import windows
    import screen
    from vnc import Vnc
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)

    def shown(name, want, timeout=30):
        started = monotonic()
        while True:
            capture(folder / name)
            width, height, pixels = screen.read_png(folder / name)
            inner, _ = screen.centred(width, height, pixels)
            wrong = [i for i in range(len(inner)) if inner[i] != want[i]]
            if not wrong:
                return monotonic() - started
            if monotonic() - started > timeout:
                x, y = wrong[0] % screen.WIDTH, wrong[0] // screen.WIDTH
                raise AssertionError(f"{name}: {len(wrong)} pixels differ, first at {x},{y}: "
                                     f"{inner[wrong[0]]:06x} for {want[wrong[0]]:06x}")
            sleep(0.2)

    focus = [e for e in windows.FOCUS if e[0] != "e"]
    steps = [focus, windows.click(600, 478), [*windows.keys("Al"), *windows.click(150, 260)]]
    viewer = Vnc(VNC_PORT)
    try:
        before = log.stat().st_size
        send("windows")
        model = windows.Compositor()
        # VMware learns where the pointer is from the first position.
        viewer.pointer(511, 383)
        sleep(0.3)
        viewer.pointer(512, 384)
        shown("windows-start.png", model.frame())
        started = monotonic()
        for n, events in enumerate(steps):
            for kind, *values in events:
                if kind == "p":
                    viewer.pointer(*values)
                else:
                    viewer.press(values[0])
                model.event(kind, *values)
                sleep(0.15)
            shown(f"windows-{n + 1}.png", model.frame())
        followed = monotonic() - started
        for kind, *values in windows.click(469, 93):
            viewer.pointer(*values)
            if model.result is None:
                model.event(kind, *values)
            sleep(0.15)
        wait_for(log, b"\n> ", 30, after=before + 9)
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        # The kernel stops the tally for its fault with a status of its own.
        crashed = re.fullmatch(r"windows\n" + re.escape(model.printed) + r"windows 0, form 0, tally (-\d+)\n> ", reply)
        if not crashed:
            raise AssertionError(f"windows: {reply!r}")
        before = log.stat().st_size
        send("screen")
        wait_for(log, b"\n> ", 30, after=before + 7)
        reply = log.read_bytes()[before:].replace(b"\r\n", b"\n").decode("ascii")
        if reply != f"screen\nlast frame {windows.frame_hash(model.frame()):08x}\n> ":
            raise AssertionError(f"screen after windows: {reply!r}")
        print(f"VMware windows: {sum(map(len, steps))} events shown within {followed:.1f} s, "
              f"the tally crashed with {crashed.group(1)} and the form went on")
    finally:
        viewer.close()
    send("halt")
    wait_for(log, b"halted\n", 10)
    print(f"VMware windows passed. Evidence in {folder}")


def check_swap_disk(folder):
    medium = (folder / "paging-flat.vmdk").read_bytes()
    # Swap slots 1 and 2 receive identical data on the first pass. Identical pages must have distinct ciphertext.
    left, right = medium[4608:8704], medium[8704:12800]
    if (not any(left) or not any(right) or left == right or bytes(range(251)) in medium or
            any(medium[512 + PAGING_SLOTS * 4096:])):
        raise AssertionError("unexpected swap extent contents")


def invalid_swap_session(folder, send):
    log = folder / "COM1.log"
    wait_for(log, MARK + b"> ", 120)
    for command in ("disk", "pages", "vmstat", "memcheck", "pagecheck", "vmstat", "pages", "halt"):
        send(command)
    wait_for(log, b"halted\n", 30)
    out = log.read_bytes().replace(b"\r", b"")
    counts = re.findall(rb"(\d+) pages free\n", out)
    if (len(counts) != 2 or counts[0] != counts[1] or b"> disk\nram\n" not in out or
            b"> memcheck\nmemory ok\n> pagecheck\npaging ok\n" not in out or
            out.count(b"swap 0/0 writes 0 ") != 2 or b"swap 0/0 writes 0 restored 1 " not in out):
        raise AssertionError(out)
    (folder / "invalid-marker.log").write_bytes(out)


def vmware(folder, extra, disk, smp, disk_mib=128, paging=False, interrupt=False, *, system=None, experiment=None):
    runner = binary("vmrun", "VMware/VMware Workstation")
    cli = binary("vmcli", "VMware/VMware Workstation")
    vmx = folder / "SlurbOS.vmx"
    if system:
        # The kernel and the volume share one disk. No optical drive.
        # The desktop session's disk is installed to open the desktop.
        system_disk.create(folder, system, disk_mib, extra == "desktop")
    else:
        shutil.copyfile(VMX, vmx)

    def running():
        listing = subprocess.run([runner, "-T", "ws", "list"], check=True, capture_output=True, text=True, timeout=45)
        return str(vmx).lower() in listing.stdout.lower()

    def send(command, enter=True):
        for pos in range(0, len(command), 12):
            run(cli, vmx, "MKS", "sendKeySequence", command[pos:pos+12])
        if enter:
            run(cli, vmx, "MKS", "sendKeySequence", "\n")

    def press():
        # HID usage 6 ("c") on the keyboard page with the left Ctrl modifier.
        run(cli, vmx, "MKS", "sendKeyEvent", "0x60007", "1")

    def capture(path):
        run(cli, vmx, "MKS", "captureScreenshot", path)

    config = re.sub(r'memsize = "[0-9]+"', f'memsize = "{MEMORY}"', vmx.read_text())
    if extra in ("paint", "form", "windows", "draw", "studio", "permissions", "clients", "workspace", "preview", "desktop", "signin", "desk", "installed", "reader", "speech", "notifications", "picker", "enlargement", "terminal", "modal", "recovery", "preferences"):
        # Pointer input arrives through the built-in VNC server, on this
        # machine only.
        config += (f'RemoteDisplay.vnc.enabled = "TRUE"\nRemoteDisplay.vnc.port = "{VNC_PORT}"\n'
                   'RemoteDisplay.vnc.ip = "127.0.0.1"\n')
    if extra == "startup":
        import startup_session
    if extra == "speech":
        import speech_session
        pipe, additions = speech_session.configure(folder)
        config += additions
    vmx.write_text(config)
    if smp:
        config = config.replace('numvcpus = "1"', f'numvcpus = "{smp}"')
        vmx.write_text(config + f'\ncpuid.coresPerSocket = "{smp}"\n')
    if paging:
        paging_disk(folder)
        with vmx.open("a", encoding="ascii") as file:
            file.write('\nide0:0.present = "TRUE"\nide0:0.fileName = "paging.vmdk"\n')
    if disk and not system:
        scratch_disk(folder, vmx, disk_mib)
    for i in range(startup_session.BOOTS if extra == "startup" else 3 if extra == "accounts" else 2 if (disk and not interrupt) or paging else 1):
        if paging and i:
            check_swap_disk(folder)
            # Damage only the start-sector complement on our own fresh
            # medium. A rejected extent must not receive a single write.
            medium = folder / "paging-flat.vmdk"
            with medium.open("r+b") as stream:
                stream.seek(64 + 16 + 8)
                stream.write(struct.pack("<I", 0))
            before = sha256(medium.read_bytes()).digest()
        run(runner, "-T", "ws", "start", vmx, "nogui")
        try:
            if experiment is not None:
                experiment(folder, send, capture)
            elif paging:
                (invalid_swap_session if i else paging_session)(folder, send)
            elif interrupt:
                interrupt_session(folder, send, press, capture, smp)
            elif extra == "lifecycle":
                import lifecycle
                lifecycle.exercise(folder, send, wait_for, MARK, i == 1, disk_mib)
            elif extra == "startup":
                startup_session.exercise(folder, send, wait_for, MARK, i, running)
            elif extra == "accounts":
                import accounts_session
                accounts_session.exercise(folder, send, wait_for, MARK, i)
            elif extra == "screen":
                screen_session(folder, send, press, capture)
            elif extra == "paint":
                paint_session(folder, send, press, capture)
            elif extra == "form":
                form_session(folder, send, press, capture)
            elif extra == "preferences":
                import preferences_session
                preferences_session.exercise(folder, send, capture, VNC_PORT, wait_for, MARK, i == 1, disk)
            elif extra == "modal":
                import modal
                modal.exercise(folder, send, capture, VNC_PORT, wait_for, MARK, i == 1, disk)
            elif extra == "terminal":
                import terminal_session
                terminal_session.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "recovery":
                import recovery
                recovery.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "speech":
                speech_session.exercise(folder, send, capture, VNC_PORT, wait_for, MARK, pipe)
            elif extra == "picker":
                import picker
                picker.exercise(folder, send, capture, VNC_PORT, wait_for, MARK, i == 1)
            elif extra == "enlargement":
                import enlargement
                enlargement.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "notifications":
                import notifications
                notifications.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "reader":
                import reader_session
                reader_session.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "installed":
                import installed
                installed.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "desk":
                import desk
                desk.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "signin":
                import signin
                signin.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra == "desktop":
                import desktop_session
                desktop_session.exercise(folder, send, capture, VNC_PORT, wait_for, MARK, i == 1, bool(system))
            elif extra in ("workspace", "preview"):
                import workspace
                workspace.exercise(folder, send, capture, VNC_PORT, wait_for, MARK, extra == "preview")
            elif extra == "clients":
                import clients
                clients.exercise(folder, send, capture, VNC_PORT, wait_for, MARK)
            elif extra in ("studio", "permissions"):
                studio_session(folder, send, capture, extra == "permissions")
            elif extra == "draw":
                draw_session(folder, send, capture)
            elif extra == "windows":
                windows_session(folder, send, press, capture)
            elif disk:
                disk_session(folder, send, capture, i == 1, smp, disk_mib)
            else:
                exercise(folder, "VMware", send, capture, extra)
        finally:
            # A startup session ends with the guest's own poweroff.
            if extra != "startup" or running():
                run(runner, "-T", "ws", "stop", vmx, "hard")
        if extra == "startup":
            startup_session.between(folder, i)
        if extra == "lifecycle":
            lifecycle.verify_disk(folder, i == 1, disk_mib)
        if extra == "accounts":
            accounts_session.between(folder, i)
        if disk and extra == "picker":
            picker.verify_disk(folder, disk_mib)
        if disk or paging:
            (folder / "COM1.log").rename(folder / f"COM1-{i}.log")
    if paging:
        if sha256(medium.read_bytes()).digest() != before:
            raise AssertionError("modified a disk with an invalid swap extent")
        print(f"VMware paging and invalid extent checks passed in {folder}")
    if disk and not interrupt and extra not in ("desktop", "modal", "preferences", "picker", "lifecycle", "accounts", "startup"):
        print(f"VMware disk, reboot, timer, page and isolation probes passed in {folder}")


def virtualbox(folder, extra, interpreter):
    vbox = binary("VBoxManage", "Oracle/VirtualBox")
    name = "SlurbOS-" + uuid4().hex[:10]

    def control(*args):
        run(vbox, "controlvm", name, *args)

    def send(command):
        for i, part in enumerate(command.split("\b")):
            if i:
                control("keyboardputscancode", "0e", "8e")
            for pos in range(0, len(part), 8):
                control("keyboardputstring", part[pos:pos+8])
                sleep(0.15)
        control("keyboardputscancode", "1c", "9c")

    run(vbox, "createvm", "--name", name, "--ostype", "Other_64", "--basefolder", folder, "--register")
    try:
        options = ["--vm-execution-engine", "interpreter"] if interpreter else []
        run(vbox, "modifyvm", name, "--cpus", "1", "--memory", "256", "--vram", "16",
            "--firmware", "efi64", "--graphicscontroller", "vmsvga", "--nic1", "none",
            "--boot1", "dvd", "--boot2", "none", "--boot3", "none", "--boot4", "none",
            "--keyboard", "ps2", "--uart1", "0x3F8", "4", "--uartmode1", "file",
            folder / "COM1.log", *options)
        run(vbox, "storagectl", name, "--name", "IDE", "--add", "ide")
        run(vbox, "storageattach", name, "--storagectl", "IDE", "--type", "dvddrive",
            "--port", "0", "--device", "0", "--medium", folder / ISO.name)
        run(vbox, "startvm", name, "--type", "headless")
        try:
            exercise(folder, "VirtualBox", send, lambda path: control("screenshotpng", path), extra)
        finally:
            control("poweroff")
    finally:
        run(vbox, "unregistervm", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("vmware", "virtualbox"))
    parser.add_argument("--iso", type=Path, default=ISO, help="test a specific SlurbOS build")
    parser.add_argument("--extra", action="store_true", help="check editing, overflow and scrolling")
    parser.add_argument("--lifecycle", action="store_true", help="test release state and reboot on a fresh --disk")
    parser.add_argument("--accounts", action="store_true", help="test saved accounts and approvals over three boots of a fresh --disk")
    parser.add_argument("--startup", action="store_true", help="restart, repair and shut down a system disk, with a shell that can fail")
    parser.add_argument("--system", action="store_true", help="run a --disk session from a system disk without the ISO")
    parser.add_argument("--offline", action="store_true", help="run offline applications and incompatible library checks")
    parser.add_argument("--repl", action="store_true", help="check the Slurb command and expression session")
    parser.add_argument("--screen", action="store_true", help="show the test picture and compare a screenshot")
    parser.add_argument("--paint", action="store_true", help="paint with the pointer through VNC")
    parser.add_argument("--form", action="store_true", help="fill in the toolkit's form through VNC")
    parser.add_argument("--preferences", action="store_true", help="test per-user settings and the screen magnifier, with optional --disk restart")
    parser.add_argument("--modal", action="store_true", help="compare console and Terminal editing, with optional --disk reboot")
    parser.add_argument("--terminal", action="store_true", help="run the Slurb shell in Terminal")
    parser.add_argument("--recovery", action="store_true", help="check Tasks with the separate stalled client image")
    parser.add_argument("--speech", action="store_true", help="test opt-in speech over a private local pipe without playback")
    parser.add_argument("--picker", action="store_true", help="exercise Draw's trusted file picker, optionally across a reboot")
    parser.add_argument("--enlargement", action="store_true", help="operate Draw and a 3D viewer side by side at 200 percent")
    parser.add_argument("--notifications", action="store_true", help="check alerts, quiet mode and screen-reader navigation")
    parser.add_argument("--reader", action="store_true", help="use the desktop reader, Text and Terminal with only the keyboard")
    parser.add_argument("--installed", action="store_true", help="launch installed desktop applications and verify private settings")
    parser.add_argument("--desk", action="store_true", help="check Files, the trusted picker, Text and revocation")
    parser.add_argument("--signin", action="store_true", help="sign in, lock and switch SlurbOS sessions")
    parser.add_argument("--desktop", action="store_true", help="launch, arrange and reopen apps in one session")
    parser.add_argument("--workspace", action="store_true", help="exercise two apps in the split workspace")
    parser.add_argument("--preview", action="store_true", help="paint the texture of an independent live 3D preview")
    parser.add_argument("--clients", action="store_true", help="check off-screen rendering, Coffee and the 3D viewer")
    parser.add_argument("--permissions", action="store_true", help="exercise a protected Draw installation and session grants")
    parser.add_argument("--studio", action="store_true", help="exercise the class-based drawing app through VNC")
    parser.add_argument("--draw", action="store_true", help="save and reopen a pixel drawing through VNC")
    parser.add_argument("--windows", action="store_true", help="two programs in the compositor's windows through VNC")
    parser.add_argument("--interpreter", action="store_true", help="use VirtualBox's software engine")
    parser.add_argument("--swap-only", action="store_true", help="exercise a dedicated paging disk with the RAM filesystem")
    parser.add_argument("--disk", action="store_true", help="two boots with a new disposable IDE disk")
    parser.add_argument("--interrupt", action="store_true", help="with --disk, press Ctrl+C during every kind of work")
    parser.add_argument("--smp", nargs="?", type=int, const=2, choices=(2, 4, 8), help="vCPUs with --disk")
    parser.add_argument("--memory", type=int, choices=(256, 1024, 3072, 5120),
                        help="VMware RAM in MiB, including high physical frame tests")
    parser.add_argument("--disk-mib", type=int, choices=(16, 64, 128, 256),
                        help="size of a fresh test disk (16 selects legacy v3)")
    args = parser.parse_args()
    if args.swap_only and (args.engine != "vmware" or args.disk or args.extra):
        parser.error("--swap-only needs VMware without --disk or --extra")
    if args.disk_mib and not args.disk:
        parser.error("--disk-mib requires --disk")
    graphical = [name for name in ("screen", "paint", "form", "windows", "draw", "studio", "permissions", "clients", "workspace", "preview", "desktop", "signin", "desk", "installed", "reader", "speech", "notifications", "picker", "enlargement", "terminal", "modal", "recovery", "preferences")
                 if getattr(args, name)]
    if graphical:
        if (len(graphical) > 1 or args.extra or args.repl or (args.disk and graphical not in (["desktop"], ["modal"], ["preferences"], ["picker"]))
                or args.swap_only or args.interrupt or args.engine != "vmware"):
            parser.error("choose one graphical test, alone, on vmware")
        args.extra = graphical[0]
    if args.lifecycle:
        if args.extra or args.repl or not args.disk or args.swap_only or args.interrupt:
            parser.error("--lifecycle needs a dedicated --disk session")
        args.extra = "lifecycle"
    if args.startup:
        if args.extra or args.repl or args.disk or args.swap_only or args.interrupt:
            parser.error("--startup creates its own system disk")
        args.extra, args.disk, args.system = "startup", True, True
    if args.system and (not args.disk or args.disk_mib == 16 or args.extra in ("lifecycle", "picker")):
        parser.error("--system needs a --disk session without --lifecycle, --picker or a legacy volume")
    if args.accounts:
        if args.extra or args.repl or not args.disk or args.swap_only or args.interrupt:
            parser.error("--accounts needs a dedicated --disk session")
        args.extra = "accounts"
    if args.offline:
        if args.extra or args.disk or args.swap_only or args.repl:
            parser.error("--offline runs a separate diskless session")
        args.extra = "offline"
    if args.repl:
        if args.extra or args.disk or args.swap_only:
            parser.error("--repl runs a separate diskless session")
        args.extra = "repl"
    if args.memory:
        if args.engine != "vmware":
            parser.error("--memory requires VMware")
        MEMORY = args.memory
    if args.smp and not args.disk:
        parser.error("--smp requires --disk")
    if args.interrupt and not args.disk:
        parser.error("--interrupt requires --disk")
    if args.disk and (args.engine != "vmware" or (args.extra and args.extra not in ("desktop", "modal", "preferences", "picker", "lifecycle", "accounts", "startup"))):
        parser.error("--disk requires vmware without --extra")
    if not args.iso.is_file():
        parser.error(f"missing ISO {args.iso}")
    tools = (("vmrun", "VMware/VMware Workstation"), ("vmcli", "VMware/VMware Workstation"))
    if args.engine == "virtualbox":
        tools = (("VBoxManage", "Oracle/VirtualBox"),)
    for name, directory in tools:
        try:
            binary(name, directory)
        except FileNotFoundError:
            parser.error(f"{name} is unavailable for {args.engine}")
    # Both engines boot exactly the bytes recorded in the test directory.
    # The source image may be replaced by a concurrent build.
    output = ROOT / "build"
    output.mkdir(exist_ok=True)
    dest = Path(tempfile.mkdtemp(dir=output, prefix=args.engine + "-"))
    system = None
    if args.system:
        if args.startup:
            import startup_session
            system = startup_session.fixture()
        else:
            system = args.iso.with_name("BOOTX64.EFI").read_bytes()
        (dest / "kernel.sha256").write_text(sha256(system).hexdigest() + "\n", encoding="ascii")
    else:
        image = dest / ISO.name
        shutil.copyfile(args.iso, image)
        (dest / "iso.sha256").write_text(sha256(image.read_bytes()).hexdigest() + "\n", encoding="ascii")
    if args.engine == "vmware":
        vmware(dest, args.extra, args.disk, args.smp, args.disk_mib or 128, args.swap_only, args.interrupt, system=system)
    else:
        virtualbox(dest, args.extra, args.interpreter)
