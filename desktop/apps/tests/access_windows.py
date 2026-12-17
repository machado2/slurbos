"""Exercise Slurb's MSAA provider from an independent COM client."""
import ctypes as C
from ctypes import c_int as Int, c_void_p as Ptr, byref
import os
import subprocess
import sys
from threading import Timer
from uuid import UUID

ole = C.WinDLL("ole32")
access = C.WinDLL("oleacc")
automation = C.WinDLL("oleaut32")
windows = C.WinDLL("user32")


class Variant(C.Structure):
    # VARIANT on Win64. The data union reserves two pointer-sized words.
    _fields_ = [("vt", C.c_ushort), ("reserved", C.c_ushort * 3),
                ("number", Int), ("pad", C.c_byte * 12)]


def child(index):
    v = Variant()
    v.vt = 3
    v.number = index
    return v


def invoke(obj, slot, types=(), args=()):
    vtable = C.cast(obj, C.POINTER(C.POINTER(Ptr))).contents
    method = C.WINFUNCTYPE(Int, Ptr, *types)(vtable[slot])
    return method(obj, *args)


def set_number(obj, index, text):
    automation.SysAllocStringLen.argtypes = [C.c_wchar_p, C.c_uint]
    automation.SysAllocStringLen.restype = Ptr
    value = Ptr(automation.SysAllocStringLen(text, len(text)))
    assert value.value
    try:
        return invoke(obj, 27, (Variant, Ptr), (child(index), value))
    finally:
        automation.SysFreeString(value)


def string(obj, slot, index):
    value = Ptr()
    result = invoke(obj, slot, (Variant, Ptr), (child(index), byref(value)))
    assert result == 0, (slot, index, hex(result & 0xffffffff))
    try:
        return C.wstring_at(value)
    finally:
        automation.SysFreeString(value)


def number(obj, slot, index):
    output = Variant()
    status = invoke(obj, slot, (Variant, Ptr), (child(index), byref(output)))
    assert status == 0 and output.vt == 3, (slot, index, status, output.vt)
    return output.number


def focus(obj):
    out = Variant()
    assert invoke(obj, 18, (Ptr,), (byref(out),)) == 0 and out.vt == 3
    return out.number


def activate(obj, index):
    return invoke(obj, 25, (Variant,), (child(index),))


def exercise(program):
    iid = C.create_string_buffer(UUID("618736e0-3c3d-11cf-810c-00aa00389b71").bytes_le)
    assert C.sizeof(Variant) == 24 and ole.CoInitializeEx(None, 2) >= 0
    obj = Ptr()
    client = subprocess.Popen([program], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    deadline = Timer(25, client.kill)
    deadline.daemon = True
    deadline.start()
    try:
        ready = client.stdout.readline().split()
        assert len(ready) == 3 and ready[0] == b"Ready", ready
        window = Ptr(int(ready[1]))
        scale = int(ready[2])
        owner = Int()
        windows.GetWindowThreadProcessId(window, byref(owner))
        assert owner.value == client.pid
        status = access.AccessibleObjectFromWindow(window, -4, iid, byref(obj))
        assert status == 0 and obj.value, (hex(status & 0xffffffff), client.poll())
        count = Int()
        status = invoke(obj, 8, (Ptr,), (byref(count),))
        assert status == 0 and count.value == 9, (status, count.value)
        assert string(obj, 10, 0) == "Order form"
        assert string(obj, 10, 2) == "Customer" and string(obj, 11, 2) == "João"
        assert number(obj, 13, 2) == 42 and number(obj, 14, 2) & 4
        assert focus(obj) == 2 and string(obj, 20, 3) == "Check"
        x, y, w, h = Int(), Int(), Int(), Int()
        assert invoke(obj, 22, (Ptr, Ptr, Ptr, Ptr, Variant),
                      (byref(x), byref(y), byref(w), byref(h), child(3))) == 0
        def edge(value):
            return (value * scale + 50) // 100
        assert w.value == edge(105) - edge(10) and h.value == edge(90) - edge(56)
        hit = Variant()
        assert invoke(obj, 24, (Int, Int, Ptr),
                      (x.value + 1, y.value + 1, byref(hit))) == 0
        assert hit.vt == 3 and hit.number == 3
        assert number(obj, 13, 7) == 51 and string(obj, 11, 7) == "15"
        assert set_number(obj, 2, "20") < 0
        for wrong in ("81", "-21", "--", "-", "1x", "1\x000", "90000000000"):
            assert set_number(obj, 7, wrong) < 0
        assert set_number(obj, 7, "-5") == 0 and client.stdout.readline().strip() == b"Applied"
        assert focus(obj) == 7 and string(obj, 11, 7) == "-5" and string(obj, 10, 5) == "Level -5"
        assert invoke(obj, 21, (Int, Variant), (1, child(4))) == 0
        assert client.stdout.readline().strip() == b"Applied"
        assert focus(obj) == 4 and not (number(obj, 14, 4) & 1)
        assert activate(obj, 3) == 0 and client.stdout.readline().strip() == b"Applied"
        assert number(obj, 14, 3) & 16 and string(obj, 20, 3) == "Uncheck"
        assert number(obj, 13, 8) == number(obj, 13, 9) == 45
        assert number(obj, 14, 8) & 16 and not (number(obj, 14, 9) & 16)
        assert string(obj, 20, 9) == "Select"
        assert activate(obj, 9) == 0 and client.stdout.readline().strip() == b"Applied"
        assert not (number(obj, 14, 8) & 16) and number(obj, 14, 9) & 16
        assert string(obj, 10, 5) == "Editing"
        assert activate(obj, 4) == 0 and client.stdout.readline().strip() == b"Applied"
        assert string(obj, 10, 5) == "Ordered" and number(obj, 14, 4) & 1
        assert activate(obj, 4) != 0 and activate(obj, 0x7fffffff) != 0
        assert activate(obj, 6) == 0 and client.stdout.readline().strip() == b"Replaced"
        assert set_number(obj, 7, "20") < 0
        assert activate(obj, 6) < 0 and invoke(obj, 8, (Ptr,), (byref(count),)) < 0
        invoke(obj, 2)
        obj = Ptr()
        assert access.AccessibleObjectFromWindow(window, -4, iid, byref(obj)) == 0 and obj.value
        assert string(obj, 10, 0) == "Replacement" and string(obj, 10, 6) == "Next"
        assert activate(obj, 1) == 0
        assert client.wait(12) == 0
        assert invoke(obj, 8, (Ptr,), (byref(count),)) < 0
        print(f"Windows MSAA at {scale}% passed for labels, text, focus, geometry, radio buttons, slider values, actions and replaced panels.")
    finally:
        deadline.cancel()
        if client.poll() is None:
            client.kill()
            client.wait()
        if obj.value:
            invoke(obj, 2)
        ole.CoUninitialize()


if __name__ == "__main__":
    for preference in ("100", "125", "200"):
        os.environ["SLURB_UI_SCALE"] = preference
        exercise(sys.argv[1])
