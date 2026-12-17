"""Two boots on a newly created test disk, with incompatible Notebook formats."""
import re
import struct


def exercise(folder, send, wait_for, mark, second, mib):
    log = folder / "COM1.log"
    wait_for(log, mark + b"> ", 150)

    def check(command, expected=""):
        start = log.stat().st_size
        send(command)
        ending = b"halted\n" if command == "halt" else b"\n> "
        wait_for(log, ending, 60, after=start)
        response = log.read_bytes()[start:].decode("ascii").replace("\r\n", "\n")
        if isinstance(expected, re.Pattern):
            assert response.startswith(command + "\n") and response.endswith("\n> "), response
            match = expected.fullmatch(response[len(command)+1:-3])
            assert match, (command, response, expected)
            return match
        expected = command + "\n" + (expected + "\n" if expected else "")
        if command != "halt":
            expected += "> "
        if response != expected:
            raise AssertionError((command, response, expected))

    def login(command, code, reply):
        pos = log.stat().st_size
        send(command)
        wait_for(log, b"Temporary code: ", 10, after=pos)
        send(code)
        if not command.startswith("login "):
            wait_for(log, b"Repeat code: ", 10, after=pos)
            send(code)
        wait_for(log, b"\n> ", 10, after=pos)
        response = log.read_bytes()[pos:].decode("ascii")
        assert code not in response and response.endswith(reply + "\n> "), response

    def export(source, name):
        msg = "portable settings and saves are readable by anyone with this copy\n"
        return check("portable " + source + " " + name,
                     re.compile(msg + r"portable data /(?:Users/ana/)?(" + name + r"/Data/\d+/State)"))[1]

    if not second:
        check("install legacy book")
        check("install modern new")
        check("install reject bad")
        check("install timeout slow")
        check("touch document")
        check("allow read book document", "read access for this session")
        check("run book", "stored original notebook")
        check("launch read book document", "opened original notebook")
        check("releases book", "active 1")
        for name in ("bad", "slow"):
            check(f"replacekeep book {name}", "application replaced, current grants retained")
            check("run book", "unchanged defaults")
            check("importprevious book", "import cancelled, data unchanged")
            check("run book", "unchanged defaults")
            check("permissions", "book read document [session]")
        check("replacekeep book new", "application replaced, current grants retained")
        check("launch read book document", "new notebook defaults")
        check("importprevious book", "data imported")
        check("run book", "opened and edited imported notebook")
        check("releases book", "active 4\navailable 1\navailable 2\navailable 3")
        check("rollbackapp book 1", "release restored, grants cleared")
        check("permissions", "no session grants")
        check("run book", "opened original notebook")
        old = check("appdata book", re.compile(
            r"active (/AppData/\d+\.1) release 1 settings 1 saves 2 cache 1 local 1\n"
            r"inactive /AppData/\d+\.2 release 4 settings 2 saves 3 cache 0 local 0"))[1]
        check("cat " + old, "reserved file")
        check("cp " + old + " copy", "reserved file")
        check("allow read book " + old, "cannot grant access")
        state = export("book", "Pocket")
        check("runportable Pocket", "opened original notebook")
        check("importdata new " + state, "data imported")
        check("run new", "opened and edited imported notebook")
        check("clearcache book", "cache cleared")
        check("run book", "opened original notebook")
        check("allow read book document", "read access for this session")
    else:
        check("permissions", "no session grants")
        check("run book", "opened original notebook")
        check("runportable Pocket", "opened original notebook")
        check("touch Pocket/unrelated")
        check("removeportable Pocket", "check unrelated files before removal")
        check("runportable Pocket", "opened original notebook")
        check("rm Pocket/unrelated")
        check("removeportable Pocket", "portable copy and its data removed")
        check("ls Pocket", "not a directory")
        check("rollbackapp book 4", "release restored, grants cleared")
        check("run book", "reopened edited notebook")
        check("install modern separate")
        check("run separate", "new notebook defaults")
        check("mv book renamed")
        check("run renamed", "reopened edited notebook")
        check("rollbackapp renamed 1", "release restored, grants cleared")
        check("run renamed", "opened original notebook")
        retained = check("appdata renamed", re.compile(
            r"active (/AppData/\d+\.1) release 1 settings 1 saves 2 cache 0 local 1\n"
            r"inactive /AppData/\d+\.2 release 4 settings 2 saves 3 cache 0 local 0"))[1]
        check("pin renamed", "pinned for this boot")
        check("allow edit renamed document", "edit access for this session")
        check("removeapp renamed", "application removed, saved data kept")
        check("apps", "no applications")
        check("permissions", "no session grants")
        check("ls Releases")
        check("importdata separate " + retained, "data imported")
        check("forgetdata " + retained, "saved data removed")
        check("importdata separate " + retained, "invalid import source")
        check("run separate", "opened and edited imported notebook")
        check("mkdir Apps")
        check("install legacy Apps/Notebook")
        login("setowner owner", "7654", "session operator enabled")
        login("adduser ana", "7651", "local session account added")
        login("adduser bia", "7652", "local session account added")
        check("lock", "locked")
        login("login ana", "7651", "signed in as ana")
        check("run /Apps/Notebook", "stored original notebook")
        private = check("appdata /Apps/Notebook", re.compile(
            r"active (/AppData/\d+\.1) release \d+ settings 1 saves 2 cache 1 local 1"))[1]
        state = export("/Apps/Notebook", "Trip")
        check("runportable Trip", "opened original notebook")
        check("logout", "signed out")
        login("login bia", "7652", "signed in as bia")
        check("appdata /Apps/Notebook", "no saved data")
        check("importdata /Apps/Notebook " + private, "invalid import source")
        # A secondary user's absolute paths stay under their own home.
        # In v3 this resolves past the 31-byte limit before lookup.
        path = "Users/bia/Users/ana/" + state
        failure = "invalid path or file kind" if mib == 16 and len(path) > 31 else "invalid import source"
        check("importdata /Apps/Notebook /Users/ana/" + state, failure)
        check("run /Apps/Notebook", "stored original notebook")
        check("logout", "signed out")
        login("login owner", "7654", "signed in as owner")
        check("importdata /Apps/Notebook /Users/ana" + private, "invalid import source")
        check("forgetdata /Users/ana" + private, "cannot remove saved data")
    check("halt", "halted")
    print(f"Notebook release checks passed on boot {1 + int(second)} in {folder}")


def verify_disk(folder, second, mib):
    """Inspect the live generations after shutdown, independently of the guest loader."""
    entries = {}
    headers = min(4096, mib * 16)
    magic = b"SFS3" if mib == 16 else b"SFS4"
    with (folder / "scratch-flat.vmdk").open("rb") as disk:
        assert disk.read(24).startswith(b"SlurbOS scratch disk v")
        disk.seek(512)
        for _ in range(headers // 2):
            versions = (disk.read(512), disk.read(512))
            header = max(versions, key=lambda data: struct.unpack_from("<I", data, 4)[0])
            if header[12] == 0:
                continue
            assert header[:4] == magic
            name = header[16:16+header[12]].decode("ascii")
            assert name not in entries
            entries[name] = header
    prefix = "Users/ana/Trip/" if second else "Pocket/"
    program = prefix + "Program/Run"
    assert entries[program][15] == 2
    names = [name for name in entries if name.startswith(prefix + "Data/") and name.endswith("/State")]
    assert len(names) == 1, names
    header = entries[names[0]]
    # Exact 19 bytes. No cache or local-only markers, capability,
    # directory entry, application identity or account information.
    expected = struct.pack("<4sIII", b"SPT1", 19, 1, 2) + bytes([7]) + b"OK"
    offset = 48 if mib == 16 else 144
    assert header[15] == 0 and struct.unpack_from("<II", header, 500) == (len(expected), 0)
    assert header[offset:500] == expected.ljust(500-offset, b"\0")
    if second:
        assert not any(name.startswith(("Pocket/", "Releases/")) for name in entries)
        for user in ("ana", "bia"):
            matches = [a for name, a in entries.items() if name.startswith("Users/" + user + "/AppData/")]
            assert len(matches) == 1 and matches[0][15] == 4
    print("Checked live disk headers and exact portable payload")
