"""The two hosts check the graph. A guest also executes the relocated code."""
def scenario(guest):
    steps = []

    def add(command, expected=""):
        steps.append((command, expected))

    def execute(command, expected):
        add(command, expected if guest else "cannot run here")

    for command in ("mkdir A", "mkdir A/Libraries", "install swatch A/Run",
                    "install ink A/Libraries/Ink", "install tone A/Libraries/Tone",
                    "install copper A/Libraries/Console", "touch sample"):
        add(command)
    path = "Swatch -> /A/Run\nConsole -> SlurbOS/Console\n"
    private = path + "Ink -> /A/Libraries/Ink\nTone -> /A/Libraries/Tone"
    add("libraries A", private)
    add("allow read A sample", "read access for this session")
    paint = "Tone ready\nInk ready\nSwatch ready\nswatch indigo"
    execute("launch read A sample", paint)
    # Moving the same objects keeps their entry and dependency grants.
    # Copies have the same bytes and a different installation identity.
    for command in ("mkdir Apps", "mkdir Applications", "mkdir A/Resources", "write A/Resources/name ocean"):
        add(command)
    add("pin A", "pinned for this boot")
    add("apps", "pinned /A/Run")
    add("copyapp A Applications/Copy", "application copied")
    add("cmp A/Resources/name Applications/Copy/Resources/name", "equal")
    add("launch read Applications/Copy sample", "access denied")
    add("moveapp A Apps/Tools", "application moved")
    add("permissions", "Apps/Tools/Run read sample [session]")
    add("libraries Apps/Tools", private.replace("/A/", "/Apps/Tools/"))
    execute("launch read Apps/Tools sample", paint)
    add("moveapp Apps/Tools Apps/Tools/Sub", "invalid path or file kind")
    add("moveapp Apps/Tools Applications/Copy", "already exists")
    add("apps clear", "application index cleared")
    execute("run Apps/Tools", paint)
    add("apps refresh", "pinned /Apps/Tools/Run\n/Applications/Copy/Run")
    add("unpin Apps/Tools", "unpinned")
    add("moveapp Apps/Tools A", "application moved")
    add("apps", "/Applications/Copy/Run")
    for command in ("mkdir B", "mkdir B/Libraries", "install picker B/Run",
                    "install copper B/Libraries/Ink", "mkdir System", "mkdir System/Libraries",
                    "install system System/Libraries/Ink", "mkdir Shared", "mkdir Shared/Ink",
                    "mkdir Shared/Ink/12", "install system Shared/Ink/12/Ink",
                    "install shared A/sh", "install private A/local", "install syscolor A/sys",
                    "mkdir work", "cd work", "mkdir Libraries", "install copper Libraries/Ink"):
        add(command)
    add("libraries /A", private)
    add("libraries /B", "Picker -> /B/Run\nInk -> /B/Libraries/Ink\nConsole -> SlurbOS/Console")
    execute("run /A", paint)
    execute("run /B", "Copper ready\npicker copper")
    add("libraries /A/sys", path.replace("Run", "sys") + "Ink -> /System/Libraries/Ink")
    add("libraries /A/sh", path.replace("Run", "sh") + "Ink -> /Shared/Ink/12/Ink")
    system = "Swatch ready\nswatch system"
    execute("run /A/sh", system)
    execute("run /A/sys", system)
    for provider, error in (("contrast", "incompatible signature"),
                            ("delayed", "incompatible suspension effect")):
        add(f"install {provider} /A/Libraries/Tone")
        # The transcript contains no initializer, even for Ink or Swatch.
        add("run /A", f"load /A/Libraries/Tone Tone.Level: {error}\nnot executable")
    add("permissions", "A/Run read sample [stale]")
    add("launch read /A /sample", "access denied")
    add("install cycle /A/Libraries/Tone")
    add("run /A", "load /A/Run: dependency cycle\nnot executable")
    add("install tone /A/Libraries/Tone")
    add("launch read /A /sample", "access denied")
    add("install copper /A/Libraries/Ink")
    add("run /A", "load /A/Libraries/Ink Ink.Color: incompatible signature\nnot executable")
    add("rm /A/Libraries/Ink")
    add("libraries /A", path + "Ink -> /System/Libraries/Ink")
    execute("run /A", system)
    add("run /A/local", "missing /A/Libraries/Ink\nload /A/local Ink.Color: missing library\nnot executable")
    add("cd /")
    add("revoke all", "session grants revoked")
    add("install settings")
    add("allow read settings sample", "read access for this session")
    execute("launch read settings sample", "saved preference")
    execute("launch read settings sample", "found preference")
    add("revoke all", "session grants revoked")
    add("halt", "halted")
    transcript = "SlurbOS kernel\n" + "".join("> " + cmd + "\n" + (s + "\n" if s else "")
                                               for cmd, s in steps)
    return [cmd for cmd, _ in steps], transcript.encode("ascii")


def lifecycle():
    steps = [
        ("mkdir Applications", ""), ("install reader Applications/book", ""),
        ("install hello other", ""), ("touch note", ""),
        ("allow edit Applications/book note", "edit access for this session"),
        ("pin Applications/book", "pinned for this boot"),
        ("apps", "pinned /Applications/book"),
        ("replacekeep Applications/book other", "application replaced, current grants retained"),
        ("releases Applications/book", "active 2\navailable 1"),
        ("cat Releases/513.1", "reserved file"),
        ("cp Releases/513.1 leak", "reserved file"),
        ("which Releases/513.1", "not found"),
        ("portable Applications/book Away", "portable settings and saves are readable by anyone with this copy\n"
         "portable data /Away/Data/1/State"),
        ("ls Away", "Program/\nData/"),
        ("ls Away/Program", "Run"),
        ("runportable Away", "Hello, world!"),
        ("touch Away/keep", ""),
        ("removeportable Away", "check unrelated files before removal"),
        ("runportable Away", "Hello, world!"),
        ("rm Away/keep", ""), ("removeportable Away", "portable copy and its data removed"),
        ("ls Away", "not a directory"),
        ("rollbackapp Applications/book 1", "release restored, grants cleared"),
        ("permissions", "no session grants"),
        ("rollbackapp Applications/book 2", "release restored, grants cleared"),
        ("run Applications/book", "Hello, world!"),
        ("removeapp Applications/book", "application removed, saved data kept"),
        ("ls Releases", ""), ("apps", "no applications"),
        ("appdata", "no saved data"), ("halt", "halted")
    ]
    transcript = "SlurbOS kernel\n" + "".join("> " + cmd + "\n" + (s + "\n" if s else "")
                                               for cmd, s in steps)
    return [cmd for cmd, _ in steps], transcript.encode("ascii")
