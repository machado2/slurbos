"""Compile the Slurb snippets in the desktop guides and check their results."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

DESKTOP = Path(__file__).resolve().parent
sys.path.insert(0, str(DESKTOP.parent))
from compiler import driver


def blocks(guide):
    contents = (DESKTOP / (guide + ".md")).read_text(encoding="utf-8")
    return re.findall(r"^```slurb\n(.*?)^```$", contents, re.M | re.S)


def program():
    # Supply the surrounding application state and shared imports. Keep
    # the snippets verbatim so obsolete API names break this check.
    form, layout, resize, command, chooser, radio, slider = blocks("toolkit")
    scene, badge, dashes, mask, transformed, clipped, portable = blocks("rendering")
    drawing, = blocks("drawing")
    update, = blocks("graphics")
    client = (DESKTOP / "apps/session.slurb").read_text(encoding="utf-8")
    if " ".join(update.split()) not in " ".join(client.split()):
        raise ValueError("The partial presentation excerpt differs from Draw")
    api = {
        "Gui": ("Panel Control Button Label TextField Command MenuItem Menu Constraints Priority Edge Position Theme "
                "RadioGroup RadioButton Slider Phase Key"),
        "Port": "FileMode FileDialog Browse Peer Event Signal",
        "Graphics": ("Image Canvas Rect Rgba Affine Vertex Mesh Pipeline Fragment RenderPass DepthBuffer SoftwareDevice "
                     "PixelFormat ImageUse ImageSpec Provider DeviceInfo RenderDevice DrawCall DrawOptions RenderBatch RenderFrame "
                     "Knot Path CoverageMask Pen LineCap LineJoin Brush Spread LinearGradient FillRule DrawTransformed Sampling "
                     "DrawingInfo ReadSdraw Sdraw Png TextLine Font GlyphMask"),
    }
    imports = "".join(f"import {module}.{item};\n" for module, items in api.items() for item in items.split())
    return f"""module Guides;
{imports}
// Type check the real native dialog without opening it during a headless test.
Thread<string> Pick(Peer peer, string suggested) {{
    {chooser}
    return job;
}}
int Buttons(Panel Form, Button Order, Button Cancel, int width, int height) {{
    let theme = Theme(false, 18);
    {layout}
    if (Position(cancel).Right != width - 16 || Position(accept).Right != width - 120) {{ return 1; }}
    return 0;
}}
int Resize(Panel Form, Button Order, int width, int height) {{
    {resize}
    let box = Position(button);
    if (box.Right - box.Left != width - 32) {{ return -1; }}
    return relaxed;
}}
int Controls() {{
    {form}
    if (!order.Click() || status.Text() != "Please enter a name.") {{ return 2; }}
    name.SetText("Ana");
    if (!order.Click() || status.Text() != "Ana") {{ return 3; }}
    let cancel = Button(w, "Cancel");
    if (Buttons(w, order, cancel, 400, 360) != 0) {{ return 4; }}
    if (Resize(w, order, 140, 100) != 1 || Resize(w, order, 144, 100) != 0) {{ return 5; }}
    let saveDocument: fn() -> void = () => {{ status.SetText("Saved"); }};
    {command}
    if (button.Click() || save.Execute()) {{ return 6; }}
    save.Enable(true);
    if (!button.Click() || status.Text() != "Saved") {{ return 7; }}
    let panel = w.Copy();
    {radio}
    if (!read.IsSelected() || !edit.Click() || status.Text() != "Make changes") {{ return 14; }}
    read.Select();
    if (edit.IsSelected() || status.Text() != "Make changes") {{ return 15; }}
    {slider}
    opacity.Focus();
    if (!Key(w, 2) || opacity.Value() != 99 || amount.Text() != "99%") {{ return 16; }}
    w.Close();
    return 0;
}}
int Rendering() {{
    let mut mesh = Mesh();
    mesh.Add(Vertex(-1.0, -1.0, 0.5, 1.0, 0.0, 1.0));
    mesh.Add(Vertex(1.0, -1.0, 0.5, 1.0, 1.0, 1.0));
    mesh.Add(Vertex(0.0, 1.0, 0.5, 1.0, 0.5, 0.0));
    mesh.Triangle(0, 1, 2);
    let mut texture = Image(1, 1, 1);
    let pixel = Rgba(92, 180, 132, 255);
    texture.Store(0, 0, pixel);
    {scene}
    {portable}
    if (finished.View().Pixel(48, 32) != pixel || finished.View().Stride() != 100) {{ return 13; }}
    if (sequence != 1 || canvas.View().Pixel(320, 240) != pixel) {{ return 8; }}
    {badge}
    {dashes}
    {mask}
    if (tile.Weight(22, 21) != 0 || tile.Weight(44, 21) != 4096 ||
        canvas.View().Pixel(384, 41) != a) {{ return 11; }}
    let mut image = Image(64, 64, 65);
    image.Paint(Rect(0, 0, 64, 64), pixel, true);
    {transformed}
    if (canvas.View().Pixel(160, 120) != pixel) {{ return 9; }}
    let hole = canvas.View().Pixel(42, 201);
    let other = canvas.View().Pixel(42, 266);
    {clipped}
    if (canvas.View().Pixel(42, 201) != hole || canvas.View().Pixel(42, 266) != other ||
        canvas.View().Pixel(64, 201) != pixel || canvas.View().Pixel(64, 266) != pixel) {{ return 12; }}
    let original = DrawingInfo();
    File.WriteBytes("Cove.sdraw", Sdraw(in image, in original));
    {drawing}
    if (document.Count <= 68 || export[0] != (byte)137) {{ return 10; }}
    return 0;
}}
[OnUnhandled(Std.ReportUnhandled)]
int Main() {{
    let result = Controls();
    if (result != 0) {{ return result; }}
    return Rendering();
}}
"""


def check():
    with tempfile.TemporaryDirectory(dir=driver.build.OUT, prefix="guides-") as folder:
        work = Path(folder)
        source = work / "guide.slurb"
        source.write_text(program(), encoding="utf-8")
        apps = DESKTOP / "apps"
        libraries = driver.dependencies(apps, work, work, {})
        (_, files, _, _, native), = driver.targets(apps, "draw", False)
        port = [path for path in files if path.parent.name == "native"]
        status = driver.compile_target("guide", [source, *port], "Guides.Main", work, "build",
                                       libraries=libraries, native=native)
        if status:
            raise RuntimeError("Could not compile desktop examples")
        subprocess.run([work / ("guide" + driver.build.EXE)], cwd=work, check=True, timeout=30)
    print("Desktop guide examples passed.")


if __name__ == "__main__":
    check()
