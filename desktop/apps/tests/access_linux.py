"""Run a real libatspi client on a disposable bus with one hidden application."""
import ast
import ctypes as C
from ctypes import c_int as Int, c_void_p as Ptr
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from threading import Timer
import time


def private(program, dpi):
    # Only the hidden Slurb process may connect to X. In particular the
    # bus launcher must not replace the user's X11 accessibility address.
    with tempfile.TemporaryDirectory(prefix="slurb-spi-") as runtime:
        env = dict(os.environ, XDG_RUNTIME_DIR=runtime, SLURB_UI_SCALE="100")
        env["SLURB_TEST_DISPLAY"] = env.pop("DISPLAY")
        for key in ("SLURB_OUTPUT_SCALES", "AT_SPI_BUS_ADDRESS", "NO_AT_BRIDGE", "DBUS_SESSION_BUS_ADDRESS"):
            env.pop(key, None)
        resource = Path(runtime) / "Xdefaults"
        resource.write_text(f"Xft.dpi: {dpi}\n", encoding="ascii")
        env["XENVIRONMENT"] = str(resource)
        subprocess.run(["dbus-run-session", "--", sys.executable, "-u", __file__,
                        program, "--private", str(dpi)], env=env, check=True, timeout=45)


def bus_call(*args):
    return subprocess.check_output(["gdbus", "call", *args], text=True, timeout=5)


def discover(address):
    for _ in range(80):
        children = bus_call("--address", address, "--dest", "org.a11y.atspi.Registry",
                            "--object-path", "/org/a11y/atspi/accessible/root", "--method",
                            "org.a11y.atspi.Accessible.GetChildren")
        match = re.search(r":[0-9]+\.[0-9]+", children)
        if match:
            return match.group()
        time.sleep(.025)
    raise AssertionError("Slurb did not register with the private accessibility bus")


def exercise(program, dpi):
    address = ast.literal_eval(bus_call("--session", "--dest", "org.a11y.Bus",
                                         "--object-path", "/org/a11y/bus", "--method",
                                         "org.a11y.Bus.GetAddress"))[0]
    assert address.startswith("unix:path=" + os.environ["XDG_RUNTIME_DIR"] + "/")
    client = subprocess.Popen([program], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              env=dict(os.environ, DISPLAY=os.environ["SLURB_TEST_DISPLAY"]))
    deadline = Timer(30, client.kill)
    deadline.daemon = True
    deadline.start()
    try:
        ready = client.stdout.readline().split()
        scale = (dpi * 100 + 48) // 96
        assert len(ready) == 3 and ready[0] == b"Ready" and int(ready[2]) == scale, ready
        owner = discover(address)
        inspect(client, address, owner, scale)
        assert client.wait(8) == 0
        print(f"Linux AT-SPI at {scale}% passed for labels, text, focus, geometry, radio buttons, slider values, actions and replaced panels.")
    finally:
        deadline.cancel()
        if client.poll() is None:
            client.kill()
            client.wait()


def inspect(client, address, owner, scale):
    # Read properties and issue real component, text and action requests
    # through the same library used by external assistive tools.
    spi = C.CDLL("libatspi.so.0")
    glib = C.CDLL("libglib-2.0.so.0")
    glib.g_free.argtypes = [Ptr]
    glib.g_free.restype = None

    def bind(name, output, *args):
        call = getattr(spi, "atspi_" + name)
        call.argtypes, call.restype = args, output
        return call

    def read(getter, obj, *args):
        ptr = getter(obj, *args, None)
        assert ptr, getter.__name__
        try:
            return C.string_at(ptr).decode()
        finally:
            glib.g_free(ptr)

    assert bind("init", Int)() == 0
    desktop = bind("get_desktop", Ptr, Int)(0)
    count = bind("accessible_get_child_count", Int, Ptr, Ptr)
    child = bind("accessible_get_child_at_index", Ptr, Ptr, Int, Ptr)
    role = bind("accessible_get_role", Int, Ptr, Ptr)
    name = bind("accessible_get_name", Ptr, Ptr, Ptr)
    states = bind("accessible_get_state_set", Ptr, Ptr)
    has = bind("state_set_contains", Int, Ptr, Int)
    component = bind("accessible_get_component_iface", Ptr, Ptr)
    focus = bind("component_grab_focus", Int, Ptr, Ptr)
    extents = bind("component_get_extents", Ptr, Ptr, Int, Ptr)
    action = bind("accessible_get_action_iface", Ptr, Ptr)
    action_name = bind("action_get_name", Ptr, Ptr, Int, Ptr)
    activate = bind("action_do_action", Int, Ptr, Int, Ptr)
    value = bind("accessible_get_value_iface", Ptr, Ptr)
    current = bind("value_get_current_value", C.c_double, Ptr, Ptr)
    minimum = bind("value_get_minimum_value", C.c_double, Ptr, Ptr)
    maximum = bind("value_get_maximum_value", C.c_double, Ptr, Ptr)
    increment = bind("value_get_minimum_increment", C.c_double, Ptr, Ptr)
    adjust = bind("value_set_current_value", Int, Ptr, C.c_double, Ptr)
    text = bind("accessible_get_text_iface", Ptr, Ptr)
    size = bind("text_get_character_count", Int, Ptr, Ptr)
    string = bind("text_get_text", Ptr, Ptr, Int, Int, Ptr)
    select = bind("text_add_selection", Int, Ptr, Int, Int, Ptr)
    selection = bind("text_get_selection", Ptr, Ptr, Int, Ptr)
    caret = bind("text_get_caret_offset", Int, Ptr, Ptr)
    clear = bind("accessible_clear_cache", None, Ptr)
    class Notification(C.Structure):
        _fields_ = [("name", C.c_char_p), ("source", Ptr), ("detail", Int), ("detail2", Int)]

    changes = []

    @C.CFUNCTYPE(None, C.POINTER(Notification), Ptr)
    def record(message, data):
        item = message.contents
        changes.append((item.name, item.detail))

    listener = bind("event_listener_new", Ptr, Ptr, Ptr, Ptr)(record, None, None)
    listen = bind("event_listener_register", Int, Ptr, C.c_char_p, Ptr)
    stop = bind("event_listener_deregister", Int, Ptr, C.c_char_p, Ptr)
    types = [b"object:state-changed:checked", b"object:state-changed:focused",
             b"object:children-changed", b"object:text-selection-changed",
             b"object:property-change:accessible-value"]
    assert listener and all(listen(listener, kind, None) for kind in types)
    glib.g_main_context_iteration.argtypes = [Ptr, Int]
    glib.g_main_context_iteration.restype = Int

    def expect(message, number):
        until = time.monotonic() + 2
        while (message, number) not in changes and time.monotonic() < until:
            if not glib.g_main_context_iteration(None, 0):
                time.sleep(.005)
        assert (message, number) in changes, (message, number, changes)

    assert desktop and count(desktop, None) == 1
    app = child(desktop, 0, None)
    assert app and role(app, None) == 75 and count(app, None) == 1
    frame = child(app, 0, None)
    assert frame and read(name, frame) == "Order form" and count(frame, None) == 9
    labels = [child(frame, i, None) for i in range(9)]
    assert all(labels)
    label, field, milk, order, status, advance, level, view_only, modify = labels
    assert [read(name, obj) for obj in labels] == ["Customer", "Customer", "Milk", "Order", "Waiting", "Next", "Balance", "Read", "Edit"]
    assert role(field, None) == 79 and has(states(field), 12)
    edit = text(field)
    assert edit and size(edit, None) == 4, (edit, size(edit, None) if edit else None)
    full = read(string, edit, 0, -1)
    assert full == "João", (full, read(string, edit, 0, 4))
    assert select(edit, 1, 3, None) and client.stdout.readline().strip() == b"Applied"
    expect(b"object:text-selection-changed", 0)
    span = selection(edit, 0, None)
    assert span and list(C.cast(span, C.POINTER(Int))[:2]) == [1, 3] and caret(edit, None) == 3
    glib.g_free(span)
    box = extents(component(milk), 0, None)
    assert box
    x, y, w, h = C.cast(box, C.POINTER(Int))[:4]
    glib.g_free(box)

    def edge(value):
        return (value * scale + 50) // 100

    assert w == edge(105) - edge(10) and h == edge(90) - edge(56), (x, y, w, h)
    slider = value(level)
    assert slider and role(level, None) == 51
    assert (minimum(slider, None), maximum(slider, None), increment(slider, None), current(slider, None)) == (-20, 80, 5, 15)
    assert adjust(slider, -5, None) and client.stdout.readline().strip() == b"Applied"
    expect(b"object:property-change:accessible-value", 0)
    clear(frame)
    assert current(slider, None) == -5 and read(name, status) == "Level -5" and has(states(level), 12)
    assert focus(component(order), None) and client.stdout.readline().strip() == b"Applied"
    expect(b"object:state-changed:focused", 1)
    clear(frame)
    assert has(states(order), 12)
    assert read(action_name, action(milk), 0) == "check"
    assert activate(action(milk), 0, None) and client.stdout.readline().strip() == b"Applied"
    expect(b"object:state-changed:checked", 1)
    clear(frame)
    assert has(states(milk), 4) and read(action_name, action(milk), 0) == "uncheck"
    assert role(view_only, None) == role(modify, None) == 44
    assert has(states(view_only), 4) and not has(states(modify), 4)
    assert read(action_name, action(modify), 0) == "select"
    assert activate(action(modify), 0, None) and client.stdout.readline().strip() == b"Applied"
    expect(b"object:state-changed:checked", 0)
    expect(b"object:state-changed:checked", 1)
    clear(frame)
    assert not has(states(view_only), 4) and has(states(modify), 4)
    assert read(name, status) == "Editing"
    assert activate(action(order), 0, None) and client.stdout.readline().strip() == b"Applied"
    clear(frame)
    assert read(name, status) == "Ordered" and not has(states(order), 8)
    assert not activate(action(order), 0, None)
    old = action(advance)
    assert activate(old, 0, None) and client.stdout.readline().strip() == b"Replaced"
    expect(b"object:children-changed:remove", 0)
    expect(b"object:children-changed:add", 0)
    assert not activate(old, 0, None)
    clear(app)
    replacement = child(app, 0, None)
    assert replacement and read(name, replacement) == "Replacement"
    assert read(name, child(replacement, 5, None)) == "Next"
    assert activate(action(child(replacement, 0, None)), 0, None)
    for kind in types:
        stop(listener, kind, None)
    bind("exit", Int)()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[2] == "--private":
        exercise(sys.argv[1], int(sys.argv[3]))
    else:
        for resolution in (96, 120, 192):
            private(sys.argv[1], resolution)
