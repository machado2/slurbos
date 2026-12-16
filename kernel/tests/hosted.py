"""Byte-for-byte kernel, compiler and static link checks for the current host."""
import os
import re
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

import build

HERE = Path(__file__).resolve().parent
SESSION = (HERE / "shell.in").read_bytes()
EXPECTED = (HERE / "shell.out").read_bytes()
BANNER = b"SlurbOS kernel\n> "
GREETING = b"Hello, world!\n"
OUT = build.OUT
# No check opens a window; kernel/tests/window.py tests the real ones.
os.environ["SLURB_SCREEN"] = "none"
sys.path.insert(0, str(HERE))
import form  # noqa: E402
import paint  # noqa: E402
import screen  # noqa: E402
import windows  # noqa: E402


def compare(actual, expected):
    if actual != expected:
        first = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                     min(len(actual), len(expected)))
        line = actual[:first].count(b"\n") + 1
        raise AssertionError(f"line {line}, byte {first}: {actual[first:first+60]!r} != "
                             f"{expected[first:first+60]!r}")


def session(data, expected, status=0, exe=build.SHELL, err=b"", timeout=5):
    result = subprocess.run([exe], input=data, capture_output=True, timeout=timeout)
    assert result.returncode == status, (result.returncode, result.stderr, result.stdout)
    compare(result.stderr, err)
    compare(result.stdout, expected)
    return result.stdout


def corpus():
    # The screen keeps the test picture without a window, and the console
    # reports the hash of its last frame once the program has ended.
    frame = b"last frame %08x\n" % screen.expected()
    session(b"screen\nrun picture\nscreen\nrun picture\nscreen\nhalt\n",
            BANNER + b"screen\nno frame shown\n> run picture\n> screen\n" + frame +
            b"> run picture\n> screen\n" + frame + b"> halt\nhalted\n")
    # Paint follows a scripted pointer and keys while the ticker computes
    # beside it, and leaves the frame its model predicts.
    session(b"paint\n" + paint.script().encode() + b"screen\nhalt\n",
            BANNER + b"paint\npaint 0, ticker kept running\n> screen\n" +
            b"last frame %08x\n> halt\nhalted\n" % paint.expected())
    # The toolkit's form works with the pointer and with the keyboard
    # alone, prints the order or the cancellation and leaves the frame its
    # model predicts.
    for events in form.SESSIONS.values():
        result, digest = form.expected(events)
        session(b"run form\n" + form.script(events).encode() + b"screen\nhalt\n",
                BANNER + b"run form\n" + result.encode() + b"> screen\nlast frame %08x\n> halt\nhalted\n" % digest)
    # Two programs in the compositor's windows: keys reach only the focused
    # one, windows move and resize, and one that crashes or closes leaves
    # the other usable. "e" ends a script with the windows still open.
    for events in windows.SESSIONS.values():
        result, digest = windows.expected(events)
        session(b"windows\n" + windows.script(events).encode() + b"screen\nhalt\n",
                BANNER + b"windows\n" + result.encode() + b"> screen\nlast frame %08x\n> halt\nhalted\n" % digest)
    session(b"ioaccount\nwrite io test\nrun iocheck io\nrunrw iocheck io\ncat io\niostat\nioaccount\npages\nhalt\n",
            BANNER + b"ioaccount\nno file requests\n> write io test\n> run iocheck io\nexit -2\n> runrw iocheck io\n> cat io\nOK\n"
            b"> iostat\nfile requests 11 retired 11 pending 0 peak 4 concurrent dispatches 11\n"
            b"active waits 0 timers 0 sleeps 0 timeouts 0\nlast wait process 0 state 6 ticks 0\n"
            b"IDE interrupts 0 fallback samples 0 sleeps 0 timeouts 0\n"
            b"> ioaccount\nprogram 21 requests 11 read 13 written 4096 cancelled 2 errors 1 max ticks 0\n"
            b"> pages\n65520 pages free\n> halt\nhalted\n")
    session(b"touch empty\nwrite dest stale\nrun transfer empty dest\ncmp empty dest\n"
            b"write src example\nrun transfer src dest\nrm src\ncat dest\nioaccount\npages\nhalt\n",
            BANNER + b"touch empty\n> write dest stale\n> run transfer empty dest\n> cmp empty dest\nequal\n"
            b"> write src example\n> run transfer src dest\n> rm src\n> cat dest\nexample\n"
            b"> ioaccount\nprogram 15 requests 2 read 7 written 7 cancelled 0 errors 0 max ticks 0\n"
            b"> pages\n65520 pages free\n> halt\nhalted\n")
    for _ in range(2):
        result = session(SESSION, EXPECTED)
        (OUT / "shell.log").write_bytes(result)
    for ending in (b"\r\n", b"\r"):
        session(SESSION.replace(b"\n", ending), EXPECTED)
    session(b"\n\b\x7fhelx\blo\nhalx\x7ft\nhello\n",
            BANNER + b"\n> helx\b \blo\n" + GREETING + b"> halx\b \bt\nhalted\n")
    session(b"echo\necho  space \nHELLO\nechoed\n\x01\xffha\tlt\n",
            BANNER + b"echo\n\n> echo  space \n space \n> HELLO\nunknown command\n"
                     b"> echoed\nunknown command\n> halt\nhalted\n")
    full = b"echo " + b"z" * 122
    session(full + b"\n" + full + b"x\b\nhello\nhalt\n",
            BANNER + full + b"\n" + full[5:] + b"\n> " + full + b"\nline too long\n"
            b"> hello\n" + GREETING + b"> halt\nhalted\n")
    session(b"disk\npages\nwrite note sample text\nls\ncat note\nrm note\ncat note\nhalt\n",
            BANNER + b"disk\nram\n> pages\n65520 pages free\n> write note sample text\n"
            b"> ls\nnote\n> cat note\nsample text\n> rm note\n> cat note\nnot found\n> halt\nhalted\n")
    # Keep an unrelated service alive across repeated faults, slot
    # reuse and reclamation, then check every accounting counter.
    capacity = b"8192" if b"swap 0/8192 " in subprocess.check_output(
        [build.SHELL], input=b"vmstat\nhalt\n", timeout=5) else b"0"
    maximum = int(capacity)
    commands, replies = bytearray(), bytearray(BANNER)
    for amount in (0, 1, 2, 3, 256, 257, 8192, 8193, maximum):
        command = f"swap {amount}\n".encode()
        commands.extend(command + b"pagecheck\n")
        response = (f"swap {amount}/{maximum} pages enabled\n".encode() if amount <= maximum
                    else b"invalid swap size\n")
        replies.extend(command + response + b"> pagecheck\npaging ok\n> ")
    session(bytes(commands) + b"pages\nhalt\n", bytes(replies) + b"pages\n65520 pages free\n> halt\nhalted\n")
    session(b"pagecheck\npagecheck\npages\nhalt\n", BANNER +
            b"pagecheck\npaging ok\n> pagecheck\npaging ok\n> pages\n65520 pages free\n> halt\nhalted\n")
    session(b"pages\nserve\n" + 200 * b"memcheck\n" + b"call 7\nstop\nvmstat\npages\nhalt\n",
            BANNER + b"pages\n65520 pages free\n> serve\nserving\n> " +
            200 * b"memcheck\nmemory ok\n> " +
            b"call 7\ntotal 7\n> stop\nservice ended 0\n> vmstat\n"
            b"4 KiB frames: resident 0 pending 0 shared pool 0 reclaimable 0\n"
            b"available 65456 system reserve 64 pressure normal\n"
            b"demand fills 3200 decommitted 600 evicted 400 refused 200\n"
            b"compressed 0 saved bytes 0 swap 0/" + capacity + b" writes 0 restored 0 stall ticks 0\n"
            b"> pages\n65520 pages free\n> halt\nhalted\n", timeout=30)
    session(b"queues\naffinity\nqueues\nqueues\npages\nhalt\n",
            BANNER + b"queues\nno foreground job\n> affinity\n16 threads, 256 resumes, identity and accounting ok\n"
            b"> queues\njob 3\ncpu 0 dispatches 800 migrations 0 peak 16 ticks 0\n"
            b"> queues\njob 3\ncpu 0 dispatches 800 migrations 0 peak 16 ticks 0\n"
            b"> pages\n65520 pages free\n> halt\nhalted\n")
    file_workers = b"64 file requests retired, 16 threads, 256 resumes, identity and accounting ok\n"
    session(b"affinity missing\ntouch data\naffinity data\nwrite data text\naffinity data\ncat data\npages\nhalt\n",
            BANNER + b"affinity missing\ninvalid file grant\n> touch data\n> affinity data\n" + file_workers +
            b"> write data text\n> affinity data\n" + file_workers + b"> cat data\ntext\n> pages\n65520 pages free\n> halt\nhalted\n")
    session(b"swarm\nswarm\npages\nhalt\n",
            BANNER + b"swarm\n128 processes on 1 online\n> swarm\n128 processes on 1 online\n"
            b"> pages\n65520 pages free\n> halt\nhalted\n")
    session(b"write text MiXeD words!\nrun upper text\ncat text\nrunrw upper text\ncat text\n"
            b"runrw upper\nrunrw upper text text\nrm text\npages\nhalt\n",
            BANNER + b"write text MiXeD words!\n> run upper text\nexit 4\n> cat text\nMiXeD words!\n"
            b"> runrw upper text\n> cat text\nMIXED WORDS!\n> runrw upper\ninvalid file grant\n"
            b"> runrw upper text text\ninvalid file grant\n> rm text\n> pages\n65520 pages free\n> halt\nhalted\n")
    # Redirection writes exactly one LF, even when the file is missing.
    # Syntax errors and mismatched file kinds must leave the target intact.
    steps = [(b"mkdir d", b""), (b"mkdir d", b"already exists\n"),
             (b"touch d/x", b""), (b"cat d/x", b""), (b"echo old>d/x", b""),
             (b"touch d/x", b""), (b"cat d/x", b"old\n"),
             (b'echo "one > two" > d/x', b""), (b"echo>>d/x", b""),
             (b"echo 'three four' >>d/x  ", b""), (b"rmdir d/x", b"not a directory\n"),
             (b"echo bad > d/x other", b"expected one output path\n"),
             (b"echo bad >>> d/x", b"expected one output path\n"),
             (b"echo bad >", b"expected one output path\n"),
             (b"echo bad >> d", b"invalid path or file kind\n"),
             (b"echo bad > missing/x", b"invalid path or file kind\n"),
             (b"cat d/x", b"one > two\n\nthree four\n"),
             (b"echo new >> d/y", b""), (b"cat d/y", b"new\n"),
             (b"echo > d/y", b""), (b"cat d/y", b"\n"),
             (b"echo replace > d/x", b""), (b"cat d/x", b"replace\n")]
    line = b"a" * 115
    steps += [(b"echo " + line + b" >> d/y", b"")] * 9
    steps += [(b"cat d/y", b"\n" + (line + b"\n") * 9)]
    session(b"".join(cmd + b"\n" for cmd, _ in steps) + b"halt\n",
            BANNER + b"".join(cmd + b"\n" + reply + b"> " for cmd, reply in steps) + b"halt\nhalted\n")
    session(b"timers\ntimers\nrun waitcheck\npages\nhalt\n",
            BANNER + b"timers\ntimers ok\n> timers\ntimers ok\n> run waitcheck\n"
                     b"> pages\n65520 pages free\n> halt\nhalted\n")
    # Directory traversal, copy independence and append across a block boundary.
    chunk = b"x" * 96
    steps = [(b"mkdir docs", b""), (b"mkdir docs/a", b""), (b"write docs/a/x abc", b"")]
    steps += [(b"append docs/a/x " + chunk, b"")] * 8
    steps += [(b"cp docs/a/x docs/copy", b""), (b"ls docs", b"a/\ncopy\n"),
              (b"affinity docs/copy", file_workers),
              (b"rm docs/a", b"invalid path or file kind\n"), (b"rm docs/a/x", b""),
              (b"rm docs/a", b""), (b"cat docs/copy", b"abc" + chunk * 8 + b"\n"),
              (b"write dest stale", b""), (b"run transfer docs/copy dest", b""),
              (b"cmp docs/copy dest", b"equal\n"), (b"cmp docs/copy docs/a/x", b"not found\n"),
              (b"cat dest", b"abc" + chunk * 8 + b"\n"), (b"run transfer docs/copy", b"exit -2\n"),
              (b"run transfer dest dest", b"invalid file grant\n"),
              (b"run transfer docs dest", b"invalid file grant\n"),
              (b"write src new", b""), (b"run memcheck src", b"private mapping ok\n"),
              (b"run transfer src dest", b""), (b"cat dest", b"new\n"), (b"cmp docs/copy dest", b"different\n"),
              (b"rm src", b""), (b"rm dest", b""),
              (b"write ../x bad", b"invalid path or file kind\n"),
              (b"mkdir missing/x", b"invalid path or file kind\n"),
              (b"rm docs/copy", b""), (b"rm docs", b""), (b"ls", b"")]
    session(b"".join(cmd + b"\n" for cmd, _ in steps) + b"halt\n",
            BANNER + b"".join(cmd + b"\n" + result + b"> " for cmd, result in steps) + b"halt\nhalted\n")
    path = b"a" * 110
    session(b"volume\nwrite " + path + b" value\ncat " + path + b"\nhalt\n",
            BANNER + b"volume\nv4 entries 512 data sectors 31743\n> write " + path +
            b" value\n> cat " + path + b"\nvalue\n> halt\nhalted\n")
    measured = subprocess.run([build.SHELL], input=b"ipcbench\ntrace\naccount\nhalt\n",
                              capture_output=True, timeout=10, check=True)
    compare(measured.stderr, b"")
    timing = re.search(rb"31 calls each, median TSC direct [1-9]\d* process [1-9]\d* "
                       rb"trace [1-9]\d* probe [1-9]\d*\n", measured.stdout)
    assert timing, measured.stdout
    compare(measured.stdout, BANNER + b"ipcbench\n" + timing.group() + b"> trace\n" +
            b"".join(f"request {i} generation 0 ticks 0 ok\n".encode() for i in range(56, 64)) +
            b"> account\nprogram 4 runs 31 ticks 0 pages 4 status 4146359\n"
            b"disk reads 1026 writes 0 flushes 0\nscrub checked 2 damaged 0\n> halt\nhalted\n")
    # K10-K12 on the host: accounting, the explanation of a stalled request,
    # ledger recovery at each commit step and the one-CPU bench. The hosted
    # clock advances only on waits, so every count is deterministic.
    session(b"account\nwaits\nservice\nwaits\nledger\nledger\nbench\nwrite a b\naccount\nhalt\n",
            BANNER + b"account\ndisk reads 1024 writes 0 flushes 0\nscrub checked 0 damaged 0\n"
            b"> waits\nno stalled requests\n> service\nservice recovered\n"
            b"> waits\nshell waited on request 2 for 0 ticks\n"
            b"request 2 waited on a direct digest call, generation 0\n"
            b"the digest was terminated before replying\n"
            b"> ledger\nledger recovered at 4 commit steps, balance 565\n"
            b"> ledger\nledger recovered at 4 commit steps, balance 1130\n"
            b"> bench\none cpu 0 ticks\n> write a b\n"
            b"> account\nprogram 18 runs 20 ticks 0 pages 4 status 0\ndisk reads 17416 writes 11 flushes 9\nscrub checked 8 damaged 0\n> halt\nhalted\n")
    session(b"balance\ndeposit 0\ndeposit 1000001\ndeposit 1000000\nrun bank\nbalance\ndeposit 42\nhalt\n",
            BANNER + b"balance\nbalance 0\n> deposit 0\ninvalid arguments\n> deposit 1000001\ninvalid arguments\n"
            b"> deposit 1000000\nbalance 1000000\n> run bank\nexit -2\n> balance\nbalance 1000000\n"
            b"> deposit 42\nbalance 1000042\n> halt\nhalted\n")
    session(b"deposit 5 9 1\ndeposit 5 1\ndeposit 5 1 2\ndeposit 5 1 1\ndeposit 9 8 1\n"
            b"deposit 5 1 1\ndeposit 6 1 1\ndeposit 6 1 2\ndeposit 5 1 1\n"
            b"write ledger bad\nrm ledger\ncat ledger\nbalance\npages\nhalt\n",
            BANNER + b"deposit 5 9 1\ninvalid arguments\n> deposit 5 1\ninvalid arguments\n"
            b"> deposit 5 1 2\nrequest out of order\n> deposit 5 1 1\ncommitted balance 5\n"
            b"> deposit 9 8 1\ncommitted balance 14\n> deposit 5 1 1\ncommitted balance 5\n"
            b"> deposit 6 1 1\nrequest amount conflict\n> deposit 6 1 2\ncommitted balance 20\n"
            b"> deposit 5 1 1\nstale request\n> write ledger bad\ninvalid path or file kind\n"
            b"> rm ledger\ninvalid path or file kind\n> cat ledger\nreserved file\n> balance\nbalance 20\n"
            b"> pages\n65520 pages free\n> halt\nhalted\n")
    # Processes on the host are coroutines over the same core: a client and
    # a service exchange messages over channels, two floating-point workers
    # take turns, every handle check is enforced and a client left without
    # its service is reported. Preemption and faults need the guest.
    session(b"tasks\nhandles\nwaits\nfair\nisolate\ntasks\naccount\nstats\nram\nhalt\n",
            BANNER + b"tasks\nping 1 sum 6\nping 2 sum 12\nping 3 sum 18\ntasks ok\n"
            b"> handles\nsealed\nhandles ok\n"
            b"> waits\n1 stalled, first process 0 program 5 receiving on channel 1\n"
            b"wait 7 job 9 process 0 program 5 receive 1 queued 0 age 0 ticks, CPU 0 pages 3 dispatches 2\n"
            b"matching endpoint held outside the process table\n> fair\nrequires guest\n> isolate\nrequires guest\n"
            b"> tasks\nping 1 sum 6\nping 2 sum 12\nping 3 sum 18\ntasks ok\n"
            b"> account\nprogram 5 runs 4 ticks 0 pages 4 status 0\n"
            b"program 6 runs 2 ticks 0 pages 4 status 0\n"
            b"program 8 runs 4 ticks 0 pages 4 status 0\n"
            b"program 9 runs 5 ticks 0 pages 4 status 1\n"
            b"disk reads 1055 writes 4 flushes 4\nscrub checked 31 damaged 0\n"
            b"> stats\nruns 15 last ticks 0 pages free 65520\n> ram\nrequires guest\n> halt\nhalted\n")
    session(b"serve\nwaitchain\nwaits\ncall 7\nstop\npages\nhalt\n",
            BANNER + b"serve\nserving\n> waitchain\nwait cycle resolved, all three processes reclaimed\n"
            b"> waits\n1 stalled, first process 1 program 6 receiving on channel 1\n"
            b"wait 2 job 4 process 1 program 6 receive 1 queued 0 age 0 ticks, CPU 0 pages 3 dispatches 1\n"
            b"wait 3 job 4 process 2 program 6 receive 2 queued 0 age 0 ticks, CPU 0 pages 3 dispatches 1\n"
            b"wait 4 job 4 process 3 program 6 receive 3 queued 0 age 0 ticks, CPU 0 pages 3 dispatches 1\n"
            b"cycle to process 1\n> call 7\ntotal 7\n> stop\nservice ended 0\n> pages\n65520 pages free\n> halt\nhalted\n")
    # Programs come from the boot volume through the loader, which refuses
    # every malformed executable, or from a file an executable was installed
    # in. A process grows its heap as far as it may, four hold more pages
    # together than the arena has, and a resident service answers callers
    # of two jobs through handles they pass it. Stack growth by faults and
    # the second processor need the guest. The spinner, which only Ctrl+C
    # stops on a host, runs in the terminal checks.
    session(b"programs\nloader\nheap\nfill\ndeep\nserve\ncall 5\nhello\ncall 7\nserve\nstop\ncall 1\nstop\n"
            b"which hello\ninstall hello\nwhich hello\nls\ncat hello\nrun hello\nrun ping\nrun nope\n"
            b"install ping\nrm hello\nwhich hello\npair\naccount\nstats\nhalt\n",
            BANNER + b"programs\nhello crash malformed guard digest ping adder spin wave reader keep grow deep "
            b"counter caller transfer memcheck waitcheck bank shell upper iocheck picture paint ticker form compositor formwindow tally slc\n> loader\nloader ok\n> heap\nheap ok\n"
            b"> fill\nfill 1808 pages resident of 65520\n> deep\ndeep ok, stack 1 page\n"
            b"> serve\nserving\n> call 5\ntotal 5\n> hello\nHello, world!\n> call 7\ntotal 12\n"
            b"> serve\nalready serving\n> stop\nservice ended 0\n> call 1\nno service\n> stop\nno service\n"
            b"> which hello\nboot\n> install hello\n> which hello\ndisk\n> ls\nhello\n"
            b"> cat hello\nexecutable\n> run hello\nHello, world!\n> run ping\nexit -2\n"
            b"> run nope\nnot found\n> install ping\n"
            b"> rm hello\n> which hello\nboot\n> pair\nrequires guest\n"
            b"> account\nprogram 0 runs 3 ticks 0 pages 4 status 0\n"
            b"program 5 runs 1 ticks 0 pages 4 status -2\n"
            b"program 11 runs 6 ticks 0 pages 2056 status 0\n"
            b"program 12 runs 1 ticks 0 pages 4 status 0\n"
            b"program 13 runs 1 ticks 0 pages 4 status 0\n"
            b"program 14 runs 2 ticks 0 pages 4 status 0\n"
            b"disk reads 1292 writes 6 flushes 4\nscrub checked 268 damaged 0\n"
            b"> stats\nruns 14 last ticks 0 pages free 65520\n> halt\nhalted\n")
    # The boot controller is the only console reader. The installed
    # twin must remain ordinary code even when it shadows the boot name.
    session(b"run shell\ninstall shell\nwhich shell\nrun shell\necho ok\nrm shell\npages\nhalt\n",
            BANNER + b"run shell\nexit -2\n> install shell\n> which shell\ndisk\n> run shell\nexit -2\n"
            b"> echo ok\nok\n> rm shell\n> pages\n65520 pages free\n> halt\nhalted\n")
    # The complete boot volume fits at once, including multi-sector images.
    programs = b"hello digest ping adder wave reader spin grow deep counter caller transfer memcheck waitcheck bank shell upper iocheck picture paint ticker form compositor formwindow tally slc".split()
    lines = [b"install " + name for name in programs] + [b"which " + name for name in programs]
    session(b"\n".join(lines + [b"halt", b""]),
            BANNER + b"".join(line + (b"\ndisk" if line.startswith(b"which ") else b"") +
                              b"\n> " for line in lines) + b"halt\nhalted\n")
    session(b"", BANNER + b"\nfatal: EOF before halt\n", 1)
    session(b"hel", BANNER + b"hel\nfatal: EOF before halt\n", 1)
    # No reader on the other end of the pipe.
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as pipe:
        result = subprocess.run([build.SHELL], input=b"halt\n", stdout=pipe,
                                stderr=subprocess.PIPE, timeout=5)
        assert result.returncode == 1
        compare(result.stderr, b"fatal: output\n")


def interactive_slurb():
    session((HERE / "repl.in").read_bytes(), (HERE / "repl.out").read_bytes(), timeout=40)

    def check(*steps):
        commands = "".join(line + "\n" for line, _ in steps)
        output = "".join(line + "\n" + (reply + "\n" if reply else "") + "> " for line, reply in steps)
        session(commands.encode() + b"pages\nhalt\n", BANNER + output.encode() +
                b"pages\n65520 pages free\n> halt\nhalted\n", timeout=40)

    check(('mkdir "my folder"', ''), ('cd "my folder"', ''), ('pwd', '/my folder'),
          ('echo keep > original', ''), ('echo abc > "a; remove original"', ''),
          ('let path = "a; remove original";', ''), ('copy {path} new', ''),
          ('Files.Copy(path,"newer");', ''), ('read original', 'keep'), ('read newer', 'abc'),
          ('move new original', 'already exists'), ('cp new original', 'already exists'),
          ('move new /', ''), ('read new', 'not found'), ('read /new', 'abc'),
          ('rmdir "/my folder"', 'current directory'), ('remove .', 'current directory'),
          ('cd ../..', 'invalid path or file kind'),
          ('pwd', '/my folder'), ('read original', 'keep'),
          ('if (true) { copy missing b; remove original; }', 'not found'), ('read original', 'keep'),
          ('write "hello code" module App; int Main() => 0;', ''),
          ('build "hello code" "hello program"', 'built'), ('which "hello program"', 'disk'),
          ('runrw upper "a; remove original"', ''), ('read {path}', 'ABC'),
          ('install hello', ''), ('which hello', 'disk'), ('cd /', ''), ('which hello', 'boot'),
          ('run "my folder/hello"', 'Hello, world!'))

    check(('echo abc > a.txt', ''), ('echo hello > "b b.txt"', ''), ('mkdir d', ''),
          ('list *.txt | where size > 0 | sort size desc', 'Bytes       Name\n6           b b.txt\n4           a.txt'),
          ('let files = previous;', ''), ('remove a.txt', ''), ('files.Count', '2'),
          ('files[1].Name', '"a.txt"'), ('files[0].Size', '6'), ('files[2].Size', 'index out of range'),
          ('let mut sum = 0;', ''), ('foreach (f in files) { sum += f.Size; }', ''), ('sum', '10'),
          ('list d | count', '0'), ('previous', '0'), ('sum += 1;', ''), ('sum', '11'),
          ('reset', ''), ('bindings', ''), ('sum', 'unknown command'),
          ('list *.missing', ''), ('previous', '[]'), ('previous.Count', '0'))

    check(('mkdir "some dir"', ''), ('echo z > "some dir/a}"', ''), ('echo a >> "some dir/a}"', ''),
          ('let dir = "some dir";', ''), ('list {dir} | sort name', 'Bytes       Name\n4           a}'),
          ('previous[0].Name', '"a}"'), ('let sourcePath = $"{dir}/a}}"', ''),
          ('read {sourcePath} | sort > sorted', ''), ('save job 1', 'saved'),
          ('remove sorted', ''), ('source job', ''), ('read sorted', 'a\nz'),
          ('list {dir} | count', '1'), ('list {2}', 'expected a path string'), ('previous', '1'),
          ('read {"some dir/a}"} | sort', 'a\nz'), ('read {3} | sort', 'expected a path string'),
          ('list {}', 'expected a path expression'))

    # Take an immutable selection from the prompt into a typed loop, then
    # replay that same selection after the directory has changed.
    check(('echo apple > "apple pie.txt"', ''), ('echo banana > banana.txt', ''), ('mkdir backup', ''),
          ('list *.txt | sort name', 'Bytes       Name\n6           apple pie.txt\n7           banana.txt'),
          ('let files = previous;', ''), ('foreach (f in files) { copy {f.Name} backup; }', ''),
          ('save copy.slurb 1', 'saved'), ('compare "apple pie.txt" "backup/apple pie.txt"', 'equal'),
          ('compare banana.txt backup/banana.txt', 'equal'), ('remove "backup/apple pie.txt"', ''),
          ('remove backup/banana.txt', ''), ('echo new > later.txt', ''), ('source copy.slurb', ''),
          ('list backup | count', '2'), ('read backup/later.txt', 'not found'))

    check(('echo TODO z > notes', ''), ('echo other >> notes', ''), ('echo TODO a >> notes', ''),
          ('echo TODO a >> notes', ''), ('cat notes | grep TODO | sort > tasks', ''),
          ('read tasks', 'TODO a\nTODO a\nTODO z'), ('read tasks | unique | count', '2'),
          ('read notes | lines | find "TODO " | sort desc | unique | save "result file"', ''),
          ('read "result file"', 'TODO z\nTODO a'), ('read notes | sort | save tasks', 'already exists'),
          ('read missing | sort > tasks', 'source not found'),
          ('read notes | bad > tasks', 'read supports lines, find, sort, unique, count and save'),
          ('read tasks', 'TODO a\nTODO a\nTODO z'), ('read notes | find absent > tasks', ''),
          ('read tasks', ''), ('let text = File.ReadText("notes");', ''), ('remove notes', ''),
          ('File.WriteText("notes",text);', ''), ('read notes | count', '4'))

    check(('echo TODO z > notes', ''), ('echo other >> notes', ''), ('echo TODO a >> notes', ''),
          ('cat notes | grep TODO | sort > "saved tasks"', ''), ('save "sort it.slurb" 1', 'saved'),
          ('remove "saved tasks"', ''), ('echo TODO b >> notes', ''), ('source "sort it.slurb"', ''),
          ('read "saved tasks"', 'TODO a\nTODO b\nTODO z'), ('TextFile("notes").Count()', '4'),
          ('{ let f = TextFile("notes"); f.Find("TODO"); f.SortDescending(); f.Show(); }',
           'TODO z\nTODO b\nTODO a'),
          ('{ let a = TextFile("notes"); let b = TextFile("saved tasks"); a.Show(); }', 'inactive text file'),
          ('read notes | sort | unique | count | save number', ''), ('read number', '4'),
          ('read notes | lines | find "TODO " | sort | unique | save fresh', ''),
          ('save repeat 1', 'saved'), ('source repeat', 'already exists'),
          ('save repeat', 'already exists'), ('save absent 1000', 'invalid history range'))

    check(('echo safe > keep', ''), ('write memo text; remove keep;', ''),
          ('echo "one; two >" >> "more space"', ''), ('cp "more space" "sp ace"', ''),
          ('save job 3', 'saved'), ('read "sp ace"', 'one; two >'), ('remove "sp ace"', ''),
          ('source job', ''), ('read "sp ace"', 'one; two >\none; two >'),
          ('read memo', 'text; remove keep;'), ('read keep', 'safe'),
          ('let dest = "my copy"', ''), ('copy keep {dest}', ''), ('save again 2', 'saved'),
          ('remove "my copy"', ''), ('source again', ''), ('read "my copy"', 'safe'),
          ('let mut x = 1; let msg = "a; b";', ''), ('x += 3', ''), ('x == 4', 'true'),
          ('let previous = 1', 'previous is reserved for the last result'),
          ('Inspect(2);', 'unexpected inspection'), ('previous', 'true'), ('msg', '"a; b"'),
          ('[Command("show")] void Show(string p) { read {p}; }', ''),
          ('help show', '[Command("show")] void Show(string p)'), ('show keep', 'safe'))

    check(('let mut n = 4;', ''), ('n = n / 0;', 'division by zero'), ('n', '4'),
          ('2147483647 + 1', 'integer overflow'), ('previous', '4'),
          ('int F(int x) => x * 2;', ''), ('F(n)', '8'), ('int F(int x) => x * 3;', ''), ('F(n)', '12'),
          ('int F(int x) => ;', '1:17: type mismatch\nint F(int x) => ;\n                ^'),
          ('F(n)', '12'), ('n', '4'),
          ('class Item { public int N; public Item(int n){ N=n; } public int Twice() => N*2; }', ''),
          ('Item(6).Twice()', '12'), ('let name = "ok";', ''), ('$"{name} {n}"', '"ok 4"'))

    check(('let mut x = "a"', ''),
          ('{ let mut i=0; while (i<14) { x=$"{x}{x}"; i+=1; } }', 'session exceeds 16 KiB'),
          ('x == "a"', 'true'), ('1 + 1', '2'))
    table = 'Bytes       Name\n' + '\n'.join(f'0           file{i}' for i in range(32))
    check(*[(f'touch file{i}', '') for i in range(32)], ('list', table),
          ('let a = previous', ''), ('let b = a', ''), ('let c = b', ''), ('c.Count', '32'),
          ('let d = a', 'session exceeds 96 saved entries'), ('b[31].Name', '"file31"'))

    session(b'int Add(int a, int b) {\r\n  return a + b;\r\n}\r\nAdd(20,22)\n'
            b'if (true) {\n:cancel\necho hi > sample\ncop\t sam\t a\nread a\n\x10\nhalt\n',
            BANNER + b'int Add(int a, int b) {\n..   return a + b;\n.. }\n> Add(20,22)\n42\n'
            b'> if (true) {\n.. :cancel\n> echo hi > sample\n> copy sample a\n> read a\nhi\n> read a\nhi\n> halt\nhalted\n',
            timeout=30)


def native_tools():
    # Compare all emitted bytes to the standalone compiler. Hosted shells
    # may link a fresh image but cannot execute it in the host process.
    source = b'module App; int Twice(int x) => 2 * x; int Main() { Print("ok"); return Twice(21); }'
    assembly = subprocess.run([build.SLURB], input=source, capture_output=True, check=True, timeout=5).stdout
    steps = [(b"pages", b"65520 pages free\n"), (b"write src " + source, b""),
             (b"compile src out", b"compiled\n"), (b"cat out", assembly),
             (b"build src demo", b"built\n"), (b"run demo", b"cannot run here\n"),
             (b"build src src", b"output would replace source\n"), (b"cat src", source + b"\n"),
             (b"write bad module Issue; int Main() { let n = 1; let n = 2; return n; }", b""),
             (b"build bad demo", b"1:43: duplicate local\n1:32: note: previous declaration\n"),
             (b"write bad module Bad; int Missing(", b""), (b"build bad demo", b"1:25: expected type\n"),
             (b"write other module Other; int Add() => 4;", b""), (b"build other demo", b"cannot link program\n"),
             (b"write mismatch module App; import User.Yield; int Main() => Yield(1);", b""),
             (b"build mismatch demo", b"unsupported instruction: sl_import User.Yield,1\ncannot link program\n"),
             (b"write wrong module App; bool Main() => true;", b""), (b"build wrong demo", b"cannot link program\n"),
             (b"which demo", b"disk\n"),
             (b"write check module Check; import User.Yield; int Main() { Yield(); return 0; }", b""),
             (b"test check", b"cannot run here\n"),
             *[((b"append wide " if i else b"write wide ") + line, b"")
               for i, line in enumerate((HERE / "wide.slurb").read_bytes().splitlines())],
             (b"test wide", b"cannot run here\n"),
             *[((b"append src2 " if i else b"write src2 ") + line, b"")
               for i, line in enumerate((HERE / "tickets.slurb").read_bytes().splitlines())],
             (b"build src2 requests", b"built\n"), (b"selfhost", b"compiler assembled\n"),
             (b"pages", b"65520 pages free\n")]
    session(b"".join(cmd + b"\n" for cmd, _ in steps) + b"halt\n",
            BANNER + b"".join(cmd + b"\n" + result + b"> " for cmd, result in steps) + b"halt\nhalted\n",
            timeout=60)


def probe(objects):
    adapter, console, *core, shell, hello = objects
    exe = OUT / ("probe" + build.EXE)

    def compile_source(source, name="probe"):
        path = OUT / (name + ".slurb")
        path.write_text(source, encoding="ascii")
        return build.module(path, name, build.HOST)

    def reject(parts, message, target=build.HOST):
        try:
            build.contracts(parts, target)
        except ValueError as exc:
            assert message in str(exc), exc
        else:
            raise AssertionError(f"expected link failure: {message}")

    reject([adapter, console, *core, shell], "Hello.Main")
    reject([adapter], "incompatible Slurb ABI", "uefi")
    handoff = build.assemble(HERE / "handoff.asm", "handoff")
    build.link(exe, [adapter, handoff])
    session(b"", b"", exe=exe)
    caller = build.assemble(build.ROOT / "compiler/tests/frame.asm", "frame")
    recursive = compile_source("""
module Layout;
import Kernel.Aligned;
public int Sum(int n) {
    if (Aligned(8, 9) != 0) { return 999; }
    if (n == 0) { return 0; }
    return n + Sum(n - 1);
}
""", "recursive")
    build.link(exe, [adapter, caller, recursive])
    session(b"", b"", exe=exe)
    mismatched = compile_source("module Hello; int Main(bool x) { return 0; }")
    reject([adapter, console, *core, shell, mismatched], "Hello.Main")
    replacement = compile_source('module Hello; int Main() { Print("Second build!\\n"); return 0; }')
    build.link(exe, [adapter, console, *core, shell, replacement])
    session(SESSION, EXPECTED.replace(GREETING, b"Second build!\n"), exe=exe)

    code = compile_source("""
module Kernel;
import Hello.Main;
import Platform.Fetch;
import Platform.Put;
import Platform.Byte;
import Platform.Extent;
import Platform.FrameRead;
import Platform.FrameWrite;
int Fib(int n) {
    if (n < 2) { return n; }
    return Fib(n - 1) + Fib(n - 2);
}
int KernelMain() {
    if (Main() != 0) { return 1; }
    if (Main() != 0) { return 2; }
    if (Put(-1, 0) != -1) { return 3; }
    if (FrameRead(Extent(), 0) != -1 || Fetch(4194304) != -1) { return 4; }
    if (FrameRead(1024, 0) != 0 || FrameWrite(1024, 4095, 42) != 0) { return 9; }
    if (FrameWrite(1024, 4096, 88) != -1 || FrameRead(1024, 4095) != 42 || FrameRead(1025, 0) != 0) { return 10; }
    if (Put(0, 256) != -1) { return 5; }
    if (Byte("a", 1) != -1) { return 6; }
    let mut sum = 0;
    let mut i = 0;
    while (false) { return 7; }
    while (true) {
        i = i + 1;
        if (i == 5) { break; }
        if (i == 3) { continue; }
        sum = sum + i;
    }
    if (sum != 7) { return 8; }
    return Fib(10) - 55;
}
""")
    build.link(exe, [adapter, console, code, hello])
    session(b"", GREETING * 2, exe=exe)

    code = build.module(HERE / "services.slurb", "services", build.HOST)
    build.link(exe, [adapter, console, *core, code, hello])
    session(b"", b"4321", exe=exe, timeout=120)
    receipts = build.module(HERE / "receipts.slurb", "receipts", build.HOST)
    build.link(exe, [adapter, console, *core, receipts, hello])
    session(b"", b"", exe=exe, timeout=30)

    interrupts = build.module(HERE / "interrupts.slurb", "interrupts", build.HOST)
    build.link(exe, [adapter, console, *core, interrupts, hello])
    session(b"", b"", exe=exe, timeout=120)
    # The guest's decoder takes its scan codes from the test instead.
    decoder = (build.PLATFORM / "x86_64/devices.slurb").read_text(encoding="ascii")
    for name in ("Scan", "Poll", "Glyph"):
        decoder = decoder.replace(f"import Platform.{name};", f"import Kernel.{name};")
    decoder = compile_source(decoder, "keydecoder")
    keys = build.module(HERE / "keys.slurb", "keys", build.HOST)
    build.link(exe, [adapter, console, decoder, keys])
    session(b"", b"", exe=exe)

    src = (build.ROOT / "kernel/core/kernel.slurb").read_text(encoding="utf-8")
    # Press Ctrl+C at one scheduling step of the second prompt, named by the
    # first two input bytes. At any step it costs that line at most: the
    # shell returns with its earlier variables, history and pages.
    broken = src.replace("import Breaks.Restart;\n", "import Breaks.Restart;\nimport Platform.Interrupt;\n"
                         "import Platform.Read;\nimport Storage.Set32;\n")
    broken = broken.replace('    Print("SlurbOS kernel\\n");\n',
                            '    let high = Read();\n    Set32(35644, high * 64 + Read());\n'
                            '    Print("SlurbOS kernel\\n");\n')
    broken = broken.replace("    Restart();\n", "    Restart();\n    Set32(35640, Get32(35640) + 1);\n"
                            "    Interrupt(Get32(35640) == 2 ? Get32(35644) : 0);\n")
    broken = compile_source(broken)
    build.link(exe, [adapter, console, *core, broken, hello])
    tail = b"> n\n4\n> pages\n65520 pages free\n> halt\nhalted\n"
    seen = 0
    for step in (*range(1, 40), *range(40, 400, 9)):
        result = subprocess.run([exe], input=bytes((step // 64, step % 64)) + b"let mut n = 4\nn = n + 1\n"
                                b"n\npages\nhalt\n", capture_output=True, timeout=10)
        assert result.returncode == 0 and result.stderr == b"", (step, result)
        out = result.stdout
        if b"^C\n" not in out:
            compare(out, BANNER + b"let mut n = 4\n> n = n + 1\n" + tail.replace(b"4", b"5"))
            break
        seen += 1
        # The assignment either never happened or was already saved.
        assert out.count(b"^C\n") == 1 and out.endswith((tail, tail.replace(b"4", b"5"))), (step, out)
    else:
        raise AssertionError("the interrupted prompt never completed")
    assert seen > 30, seen

    bad = compile_source(src.replace("Info(0) != 1", "Info(0) != 2"))
    build.link(exe, [adapter, console, *core, bad, hello])
    session(b"", b"fatal: boot record\n", 1, exe)

    for expr in ("2147483647 + 1", "-2147483648 / -1", "7 / 0"):
        code = compile_source("module Kernel; int KernelMain() { return " + expr + "; }")
        build.link(exe, [adapter, code])
        session(b"", b"", 1, exe, b"fatal: arithmetic or bounds\n")

    for body in ("return Foo(1);", "return Foo(false, 0);", "return true;", "break;",
                 "if (true) { return 1; }", "return 2147483648;", "return Missing();",
                 'Print(1); return 0;', "let x = 0; x = 1; return x;"):
        source = "module Test; int Foo(int x,int y) { return x+y; }\nint Main() {" + body + "}"
        result = subprocess.run([build.SLURB], input=source.encode(), capture_output=True, timeout=5)
        assert result.returncode == 1 and result.stderr.startswith(b"2:"), (body, result)


# Commands the terminal tests stop with Ctrl+C, and how long they run first.
STOPS = [(b"run spin", 0.3), (b"selfhost", 1.0), (b"while (true) { }", 0.3), (b"run spin", 0.05)]


def stop_list():
    # Without a window the picture's clock does not wait, so only a shown
    # picture lasts until Ctrl+C.
    shown = [(b"run picture", 0.5)] if os.environ.get("SLURB_SCREEN") != "none" else []
    return STOPS + shown


def terminal():
    if sys.platform == "win32":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        log = OUT / "console.log"
        subprocess.run([sys.executable, HERE / "windows_console.py", build.SHELL, log],
                       startupinfo=startup, creationflags=subprocess.CREATE_NEW_CONSOLE,
                       timeout=60, check=True)
        return
    import pty
    import select
    import termios
    import fcntl
    master, slave = pty.openpty()
    original = termios.tcgetattr(slave)

    def controlling():
        # Ctrl+C raises SIGINT only in a terminal's foreground process group.
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    with subprocess.Popen([build.SHELL], stdin=slave, stdout=slave, stderr=slave,
                          preexec_fn=controlling) as child:
        try:
            seen = b""

            def read_until(suffix, timeout=10):
                nonlocal seen
                deadline = monotonic() + timeout
                while not seen.replace(b"\r\n", b"\n").endswith(suffix):
                    assert select.select([master], [], [], max(0, deadline-monotonic()))[0], seen
                    seen += os.read(master, 4096)
                return seen.replace(b"\r\n", b"\n")

            compare(read_until(b"> "), BANNER)
            assert not termios.tcgetattr(slave)[3] & (termios.ICANON | termios.ECHO)
            os.write(master, b"hellx\bo\r?\r" + b"echo text\r" * 30)
            read_until(b"> echo text\ntext\n> ")
            os.write(master, b"let mut k = 7\r")
            read_until(b"> let mut k = 7\n> ")
            # Ctrl+C stops a process that never calls the kernel, the
            # compiler, which runs for seconds, and a Slurb cell that never
            # ends, with nothing more printed. The session keeps k.
            for command, delay in stop_list():
                os.write(master, command + b"\r")
                read_until(b"> " + command + b"\n")
                sleep(delay)
                os.write(master, b"\x03")
                read_until(b"> " + command + b"\n^C\n> ")
            # Keys typed before Ctrl+C are dropped, keys typed after it kept.
            os.write(master, b"run spin\recho lost")
            read_until(b"> run spin\n")
            sleep(0.3)
            os.write(master, b"\x03")
            read_until(b"> run spin\n^C\n> ")
            os.write(master, b"k\r")
            read_until(b"> k\n7\n> ")
            os.write(master, b"echo kept\r")
            read_until(b"> echo kept\nkept\n> ")
            # A command that ends by itself leaves what was typed meanwhile.
            # The loop takes a fraction of a second.
            os.write(master, b"while (k < 100000) { k += 1; }\r")
            read_until(b"> while (k < 100000) { k += 1; }\n")
            os.write(master, b"echo after\r")
            read_until(b"> while (k < 100000) { k += 1; }\n> echo after\nafter\n> ")
            # At the prompt Ctrl+C is a key: it discards the line.
            os.write(master, b"abc")
            read_until(b"> abc")
            os.write(master, b"\x03")
            read_until(b"> abc^C\n> ")
            os.write(master, b"hello\rhalt\r")
            result = read_until(b"halted\n")
            stops = b"".join(b"> " + command + b"\n^C\n" for command, _ in stop_list() + [(b"run spin", 0)])
            compare(result, BANNER + b"hellx\b \bo\n" + GREETING + b"> ?\nunknown command\n" +
                    b"> echo text\ntext\n" * 30 + b"> let mut k = 7\n" + stops +
                    b"> k\n7\n> echo kept\nkept\n" +
                    b"> while (k < 100000) { k += 1; }\n> echo after\nafter\n> abc^C\n> hello\n" +
                    GREETING + b"> halt\nhalted\n")
            assert child.wait(timeout=5) == 0 and termios.tcgetattr(slave) == original
            (OUT / "terminal.log").write_bytes(result)
        finally:
            if child.poll() is None:
                child.kill()
            os.close(master)
            os.close(slave)


def window():
    """The picture in a real window, read back from the window system,
    where there is one: always on Windows, with an X11 DISPLAY on Linux."""
    if sys.platform != "win32" and not os.environ.get("DISPLAY", "").startswith(":"):
        print("No X11 display: skipped the screen window check.", flush=True)
        return
    del os.environ["SLURB_SCREEN"]
    try:
        subprocess.run([sys.executable, HERE / "window.py", Path(build.SHELL).resolve()],
                       timeout=60, check=True)
        # Ctrl+C gives the screen back while the picture is shown.
        terminal()
    finally:
        os.environ["SLURB_SCREEN"] = "none"


def test(objects):
    corpus()
    interactive_slurb()
    native_tools()
    probe(objects)
    terminal()
    window()
    print("Passed compiler, static link, shell, device, interactive terminal and screen checks.", flush=True)
