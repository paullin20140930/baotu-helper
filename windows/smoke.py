
"""Run from the extracted MHXY directory with its bundled python.exe."""

import subprocess
import wave
import winsound
import time
import tkinter as tk
import hashlib
import tempfile
import textwrap

from tkinter import ttk
from PIL import Image
from pathlib import Path
from mhxy.desktop import Assistant
from mhxy.ocr import create_engine
from mhxy.market.scan import scan
from mhxy.baotu.scanner import BaotuScanner
from mhxy import update


with wave.open("mhxy/alert.wav", "rb") as sound:
    assert sound.getnframes() > 0 and sound.getsampwidth() == 2

root = tk.Tk()
root.iconbitmap(default=str(Path("windows/assistant.ico").resolve()))

app = Assistant(root)

assert app.updates.enabled
assert app.updates.current == Path("windows/VERSION").read_text().strip()
assert app.updates.button.cget("text") == "检查更新"

for name in ("打图", "摆摊", "装备", "梦魇夜叉", "天地", "快捷键"):
    app.show(name)
    root.update()

    assert app.pages[name][0].winfo_ismapped()

    if name == "装备":
        gear = app.pages[name][1]
        assert len(gear.slots.get_children()) == 11 and gear.active
        assert gear.reference.get() == "当前穿戴"

    if name == "摆摊":
        market = app.pages[name][1]
        market.directory_path = Path("Samples").resolve()
        market.begin_watch()

        assert market.watcher is not None
        assert market.key_timer is not None
        assert market.period.get() == "近 7 天"
        assert market.history.file.is_file()

        def wait_for(condition):
            deadline = time.monotonic() + 8

            while not condition():
                if time.monotonic() > deadline:
                    raise AssertionError(
                        "Floating controls did not synchronize"
                    )

                root.update()
                time.sleep(.02)

        wait_for(app.floating.market.winfo_ismapped)

        assert app.floating.window.attributes("-topmost")

        for expected in (False, True):
            row = app.floating.market
            row.event_generate("<ButtonPress-1>", x=10, y=10)
            row.event_generate("<ButtonRelease-1>", x=10, y=10)

            assert bool(market.watcher) == expected

        market.toggle_panel()
        panel = market.panel

        panel.names[0] = "吸血"
        market.result = ([("sell", "吸血", 855555)], [], {})
        market.update_panel()

        root.update()

        assert len(panel.cells) == 20
        assert panel.window.attributes("-topmost")

        panel.cells[0].event_generate("<Enter>")

        assert "855,555" in panel.detail.cget("text")

        market.toggle_panel()

        assert market.panel is None and market.watcher

        market.result = None
        market.configure()

        root.update()

        for widget in app.pages[name][0].winfo_children():
            if isinstance(widget, tk.Toplevel):
                widget.destroy()

        fields = ("出售", "土属性吸收", "798888")

        dialog = market.dialog(
            "人工核对",
            ("类型", "名称", "价格"),
            fields,
            lambda _: None,
            quote=True,
            preview=Image.new("RGB", (159, 53))
        )

        root.update()

        assert dialog.preview.width() == 398

        entries = [
            w for w in dialog.winfo_children()
            if isinstance(w, ttk.Entry)
        ]

        assert tuple(
            w.get() for w in entries if w.winfo_ismapped()
        ) == fields

        dialog.destroy()

    if name in ("梦魇夜叉", "天地"):
        yacha = app.pages[name][1]

        if name == "梦魇夜叉":
            from mhxy.notice import Notices

            assert Notices(None).phrase.size
            assert yacha.chat.get()

        if name == "天地":
            from mhxy.tiandi import Tiandi

            assert Tiandi().glyphs["di"].shape == (16, 16)
            assert yacha.sky.get() and yacha.earth.get()

        yacha.mark(
            (10, 10, 400, 300),
            [(120, 100, 60, 16)]
        )

        root.update()

        assert yacha.overlay.winfo_ismapped()

    if name == "梦魇夜叉":
        app.nav.tabs["装备"][0].event_generate(
            "<ButtonRelease-1>",
            x=4,
            y=4
        )

        root.update()

        assert app.active == app.nav.current == "装备"
        assert yacha.overlay is None

    app.show("首页")

    if name == "装备":
        assert not gear.active and gear.timer is None

    if name in ("梦魇夜叉", "天地"):
        assert yacha.overlay is None

    root.update()

    if name == "摆摊":
        assert not market.active
        assert market.key_timer is None
        assert market.watch_timer is None

root.destroy()

print("Desktop page tests passed", flush=True)


# OCR tests

engine = create_engine()

for pattern, expected in [
    ("test_img1*", ("sell", "否定信仰", 498888)),
    ("test_img4*", ("buy", "连击", 500000)),
]:
    sample = next(Path("Samples").glob(pattern))

    rows, issues = scan(sample, engine)

    print(
        f"{sample.name}: {len(rows)} quotes, "
        f"{len(issues)} warnings",
        flush=True
    )

    if expected not in rows:
        raise AssertionError(
            ascii((sample.name, expected, rows[:3], issues[:3]))
        )


# Dependency and AutoHotkey tests

import mss
from pynput import keyboard, mouse

subprocess.run(
    [
        "hotkeys/AutoHotkey64.exe",
        "/ErrorStdOut",
        "hotkeys/SuiteHotkeys.ahk",
        "--self-test"
    ],
    timeout=25,
    check=True
)

print("AutoHotkey self-test passed", flush=True)


# Rehearse the installer in a disposable copy.
# Keep the main test interpreter outside it so that
# the separate old process really releases all DLLs.

archive = Path("../../MHXY-Win7-x64.zip").resolve()

with tempfile.TemporaryDirectory(
    dir=".",
    ignore_cleanup_errors=True
) as tmp:

    parent = Path(tmp).resolve()
    base = parent / "MHXY"

    update.unpack(
        archive,
        parent,
        app.updates.current
    )

    (base / update.VERSION).write_text("0.0.1")
    (base / "keep.txt").write_text("keep")

    info = dict(
        number=app.updates.current,
        url=archive.as_uri(),
        size=archive.stat().st_size,
        digest=hashlib.sha256(
            archive.read_bytes()
        ).hexdigest()
    )

    work = update.prepare(
        base,
        info,
        lambda _: None
    )

    (work / "hotkeys").write_text(
        "on",
        encoding="ascii"
    )

    # Verify the restarted process itself,
    # not just the launcher's manifest.

    entry = work / "MHXY/app.pyw"

    probe = textwrap.dedent("""
        import ctypes
        import time
        import traceback

        probe_deadline = time.monotonic() + 20

        def probe_restart():
            try:
                admin = bool(
                    ctypes.windll.shell32.IsUserAnAdmin()
                )

                page = app.active

                hot_page = app.pages.get("快捷键")
                hot = hot_page[1] if hot_page else None
                mode = hot.update_mode() if hot else None
                hwnd = getattr(hot, "hwnd", None)

                if admin and page == "首页" and mode == "on":
                    app.close()

                    (base / "restart-ok").touch()
                    return

                if time.monotonic() < probe_deadline:
                    root.after(250, probe_restart)
                    return

                raise RuntimeError(
                    f"Restart verification failed: "
                    f"admin={admin}, "
                    f"page={page!r}, "
                    f"hotkey_mode={mode!r}, "
                    f"hwnd={hwnd}"
                )

            except Exception:
                (base / "restart-error.txt").write_text(
                    traceback.format_exc(),
                    encoding="utf8"
                )

                app.close()

        root.after(250, probe_restart)
        root.mainloop()
    """).strip()

    source = entry.read_text(encoding="utf8")

    assert source.count("root.mainloop()") == 1, (
        "Unexpected app.pyw entry point"
    )

    source = source.replace(
        "root.mainloop()",
        probe
    )

    # Catch syntax and indentation errors before launching.

    compile(source, str(entry), "exec")

    entry.write_text(
        source,
        encoding="utf8"
    )

    print(
        "Restart probe injected and syntax validated",
        flush=True
    )

    subprocess.run(
        [
            str(base / "python/python.exe"),
            "-E",
            "-s",
            "-B",
            "-c",
            "from pathlib import Path; "
            "from mhxy.update import detach; "
            "import sys; "
            "detach(Path.cwd(), Path(sys.argv[1]))",
            str(work)
        ],
        cwd=str(base),
        check=True,
        timeout=20
    )

    print(
        "Waiting for installer startup handshake...",
        flush=True
    )

    deadline = time.monotonic() + 75

    while work.exists() and time.monotonic() < deadline:
        time.sleep(.25)

    assert not work.exists(), (
        "Installer did not complete the startup handshake"
    )

    assert (
        (base / update.VERSION).read_text().strip()
        == app.updates.current
    )

    assert (base / "keep.txt").read_text() == "keep"

    print(
        "Installer handshake completed",
        flush=True
    )

    # Wait for the restarted application and AHK initialization.

    print(
        "Waiting for admin restart and hotkey restoration...",
        flush=True
    )

    ok_file = base / "restart-ok"
    error_file = base / "restart-error.txt"

    deadline = time.monotonic() + 30

    while time.monotonic() < deadline:
        if ok_file.is_file() or error_file.is_file():
            break

        time.sleep(.25)

    if error_file.is_file():
        raise AssertionError(
            error_file.read_text(encoding="utf8")
        )

    assert ok_file.is_file(), (
        "Admin restart or background hotkey restore timed out"
    )

    print(
        "Admin restart and background hotkey restoration passed",
        flush=True
    )

    # Wait for the restarted Python process to release its DLLs.
    # Rename and restore a DLL inside the disposable test copy
    # instead of deleting it.

    dll = base / "python/DLLs/libcrypto-1_1-x64.dll"
    renamed_dll = dll.with_suffix(".dll.smoke-test")

    if dll.is_file():
        deadline = time.monotonic() + 15

        while True:
            try:
                dll.rename(renamed_dll)
                renamed_dll.rename(dll)
                break

            except PermissionError:
                if time.monotonic() >= deadline:
                    raise AssertionError(
                        "Restarted Python process did not release its DLLs"
                    )

                time.sleep(.25)

    print(
        "Installer restart smoke test passed",
        flush=True
    )

print("All smoke tests passed", flush=True)
