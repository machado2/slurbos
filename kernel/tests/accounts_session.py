"""Accounts and approvals on a disposable disk across three VMware boots."""


def exercise(folder, send, wait_for, mark, boot):
    log = folder / "COM1.log"
    ready = {0: mark + b"> ", 1: mark + b"locked, use users or login NAME\n> ",
             2: mark + b"accounts from another machine, the operator must sign in\n> "}[boot]
    wait_for(log, ready, 150)

    def command(line, *codes, expected=None):
        start = log.stat().st_size
        send(line)
        for prompt, code in codes:
            wait_for(log, prompt, 20, after=start)
            send(code)
        wait_for(log, b"halted\n" if line == "halt" else b"\n> ", 60, after=start)
        reply = log.read_bytes()[start:].decode("ascii").replace("\r\n", "\n")
        assert all(code not in reply for _, code in codes), reply
        if expected is not None:
            assert reply.endswith("\n" + (expected + "\n" if expected else "") + "> "), (line, reply, expected)
        return reply

    def add(line, code, expected):
        command(line, (b"Code: ", code), (b"Repeat code: ", code), expected=expected)

    def login(name, code, works=True):
        command("login " + name, (b"Code: ", code),
                expected="signed in as " + name if works else "sign-in failed")

    if boot == 0:
        command("mkdir Apps")
        command("install reader Apps/reader")
        add("setowner op", "operator-one", "operator account saved")
        add("adduser ana", "first-ana", "account saved")
        command("lock", expected="locked")
        login("ana", "first-ana")
        command("write page salad", expected="")
        command("write other plain", expected="")
        command("allow read /Apps/reader page", expected="read access saved")
        command("allow edit /Apps/reader other", expected="edit access saved")
        command("revoke /Apps/reader other", expected="access revoked")
        command("passwd", (b"Your current code: ", "first-ana"), (b"New code: ", "second-ana"),
                (b"Repeat code: ", "second-ana"), expected="code changed")
    elif boot == 1:
        command("whoami", expected="locked")
        command("cat Users/ana/page", expected="locked, use users or login NAME")
        command("users", expected="op (operator)\nana")
        login("ana", "first-ana", False)
        login("ana", "second-ana")
        command("permissions", expected="Apps/reader read Users/ana/page [saved]")
        command("launch read /Apps/reader page", expected="salad")
        command("launch read /Apps/reader other", expected="access denied")
        # A rename is saved by the time the next prompt appears.
        command("mv page renamed", expected="")
        command("logout", expected="signed out")
        login("ana", "second-ana")
        command("launch read /Apps/reader renamed", expected="salad")
    else:
        login("ana", "second-ana", False)
        command("login op", (b"Code: ", "operator-one"),
                expected="signed in as op\nother accounts need a new code, use passwd NAME")
        command("users", expected="op (operator)\nana (needs a new code)")
        command("passwd ana", (b"Your current code: ", "operator-one"), (b"New code: ", "third-ana"),
                (b"Repeat code: ", "third-ana"), expected="code changed")
        command("lock", expected="locked")
        login("ana", "third-ana")
        command("permissions", expected="no grants")
        command("launch read /Apps/reader renamed", expected="access denied")
        command("cat renamed", expected="salad")
    command("halt")
    print(f"Saved account checks passed on boot {boot + 1} in {folder}")


def between(folder, boot):
    """No code reaches the disk. The last boot gets firmware without the
    secret, as if the disk had moved to another machine."""
    (medium,) = folder.glob("*-flat.vmdk")
    disk = medium.read_bytes()
    for code in (b"operator-one", b"first-ana", b"second-ana", b"third-ana"):
        assert code not in disk, code
    assert b"SLA1" in disk and b"SLG1" in disk
    if boot == 1:
        (folder / "nvram").unlink()
