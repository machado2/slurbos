"""Drive the real Linux D-Bus adapter using a private, deterministic portal."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

SERVICE = "org.freedesktop.portal.Desktop"
ENDPOINT = "/org/freedesktop/portal/desktop"
API = "org.freedesktop.portal.FileChooser"


def private(program, root):
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus(private=True)
    context = GLib.MainContext.default()
    env = dict(os.environ, DISPLAY=os.environ["SLURB_TEST_DISPLAY"], NO_AT_BRIDGE="1")
    log = []

    def send(sender, path, dest, result, urls):
        message = dbus.lowlevel.SignalMessage(path, "org.freedesktop.portal.Request", "Response")
        message.set_destination(dest)
        data = {"uris": dbus.Array(urls, signature="s")} if urls is not None else {}
        data["ignored"] = dbus.Int32(9)
        message.append(result, data, signature="ua{sv}")
        sender.send_message(message)
        sender.flush()

    other = dbus.SessionBus(private=True)

    closed = []

    class Request(dbus.service.Object):
        @dbus.service.method("org.freedesktop.portal.Request", in_signature="", out_signature="")
        def Close(self):
            closed.append(True)

    class Portal(dbus.service.Object):
        @dbus.service.method(API, in_signature="ssa{sv}", out_signature="o", sender_keyword="who")
        def OpenFile(self, parent, title, options, who=None):
            return self.respond("open", parent, title, options, who)

        @dbus.service.method(API, in_signature="ssa{sv}", out_signature="o", sender_keyword="who")
        def SaveFile(self, parent, title, options, who=None):
            return self.respond("save", parent, title, options, who)

        def respond(self, mode, parent, title, options, who):
            log.append((mode, parent, title, options))
            peer = who[1:].replace(".", "_")
            path = f"{ENDPOINT}/request/{peer}/{options['handle_token']}"
            # Unicast permits testing messages that would be missed if
            # the client waited until it received the method return.
            send(other, path, who, 0, ["file:///wrong-sender"])
            send(bus, path + "_old", who, 0, ["file:///other-request"])
            if self.outcome == "abort":
                self.request = Request(bus, path)
            elif self.outcome == "lost":
                bus.release_name(SERVICE)
            else:
                send(bus, path, who, *self.outcome)
            return dbus.ObjectPath(path)

    def exercise(mode, expected, missing=False):
        suggested = root / ("Maré.png" if mode == "export" else "São Paulo.sdraw")
        child_env = env.copy()
        if missing:
            child_env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        count = len(log)
        command = "abort" if not missing and service.outcome == "abort" else mode
        with subprocess.Popen([program, "--chooser", command, suggested], env=child_env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            until = time.monotonic() + 8
            while child.poll() is None and time.monotonic() < until:
                while context.pending():
                    context.iteration(False)
                time.sleep(.01)
            if child.poll() is None:
                child.kill()
                child.wait()
                raise AssertionError(("portal timed out", mode, expected))
            out, err = child.communicate()
            assert child.returncode == 0 and out.decode() == (expected or str(suggested)) + "\n", (mode, expected, out, err)
        if missing:
            assert len(log) == count
            return
        assert len(log) == count + 1
        actual, owner, title, opts = log[-1]
        assert ("save" if mode == "export" else mode) == actual and re.fullmatch("x11:[0-9a-f]+", owner)
        cap, label = {"save": ("Save drawing", "Slurb drawings"), "open": ("Open drawing", "Drawing files"),
                      "export": ("Export PNG", "PNG images")}[mode]
        assert title == cap and opts["accept_label"] == "Choose"
        assert bytes(opts["current_folder"]) == os.fsencode(root) + b"/\0"
        assert opts["filters"][1] == ("All files", [(0, "*")])
        suffixes = ["*.sdraw"] if mode == "save" else ["*.sdraw", "*.png", "*.ppm"]
        if mode == "export":
            suffixes = ["*.png"]
        assert opts["filters"][0] == (label, [(0, s) for s in suffixes])
        if mode != "open":
            assert opts["current_name"] == suggested.name
        else:
            assert "current_name" not in opts

    exercise("open", "<unavailable>", missing=True)
    assert bus.request_name(SERVICE) == dbus.bus.REQUEST_NAME_REPLY_PRIMARY_OWNER
    service = Portal(bus, ENDPOINT)
    for mode, url, expected in [
            ("open", "file:///tmp/A%C3%A7%C3%A3o%20%231+2.png", "/tmp/Ação #1+2.png"),
            ("save", "file://localhost/tmp/S%C3%A3o%20Paulo.sdraw", "/tmp/São Paulo.sdraw"),
            ("export", "file:///a/ink%20.png", "/a/ink .png"),
            ("open", "file:///a/end%20", "/a/end "),
            ("open", "file:///a/%F0%9F%8C%8A%3F%25.png", "/a/🌊?%.png"),
            ("open", "file:///a/" + "dir/" * 90 + "b.png", "/a/" + "dir/" * 90 + "b.png")]:
        service.outcome = 0, [url]
        exercise(mode, expected)
    service.outcome = 1, None
    exercise("open", "")
    for result in [(2, None), (0, []), (0, None), (0, ["file:///a", "file:///b"])]:
        service.outcome = result
        exercise("save", "<unavailable>")
    for url in ("https://example.invalid/a", "file://other/path", "file:///a#x", "file:///x?", "file:///a%",
                "file:///a%1", "file:///a%00", "file:///a%C0%AF", "file:///a%ED%A0%80", "file:///a%E2%82"):
        service.outcome = 0, [url]
        exercise("open", "<unavailable>")
    service.outcome = "abort"
    exercise("open", "")
    while context.pending():
        context.iteration(False)
    assert closed == [True]
    service.outcome = "lost"
    exercise("open", "<unavailable>")
    assert not list(root.iterdir())
    print(f"Linux file chooser passed {len(log)} private portal requests and the missing bus check.")


def run(program):
    with tempfile.TemporaryDirectory(prefix="Slurb chooser ") as resources:
        root = Path(resources) / "Ação 1"
        root.mkdir()
        env = dict(os.environ, XDG_RUNTIME_DIR=resources)
        env["SLURB_TEST_DISPLAY"] = env.pop("DISPLAY")
        env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        subprocess.run(["dbus-run-session", "--", sys.executable, "-u", __file__, program, root],
                       env=env, timeout=70, check=True)


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 2:
        run(exe)
    else:
        private(exe, Path(sys.argv[2]))
