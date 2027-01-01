
"""Run from the extracted MHXY directory with its bundled python.exe."""

import os
import json
import subprocess
import wave
import winsound
import time
import tkinter as tk
import hashlib
import tempfile
import textwrap
import shutil
import re

from tkinter import ttk
from PIL import Image
from pathlib import Path
from mhxy.desktop import Assistant
from mhxy.ocr import create_engine
from mhxy.market.scan import scan
from mhxy.baotu.scanner import BaotuScanner
from mhxy import update


# Desktop page tests

# Isolate preferences from the runner account. Keep the directory alive
# until all smoke tests have finished.
smoke_profile = tempfile.TemporaryDirectory(prefix="mhxy-smoke-profile-")
os.environ["APPDATA"] = smoke_profile.name

with wave.open("mhxy/alert.wav", "rb") as sound:
    assert sound.getnframes() > 0 and sound.getsampwidth() == 2

root = tk.Tk()
root.iconbitmap(default=str(Path("windows/assistant.ico").resolve()))

app = Assistant(root)

assert app.updates.enabled
assert app.updates.current == Path("windows/VERSION").read_text().strip()
assert app.updates.button.cget("text") == "检查更新"
assert app.alert_sound.level() == 100
assert app.spawns.alert_sound is app.alert_sound
assert app.spawns.flags["星宿"].get()
assert not app.spawns.star_chosen
app.alert_sound.set_volume(35)
assert app.alert_sound.level() == 35 and app.alert_sound.volume_text.get() == "35%"
app.ui_state.save()
assert app.ui_state.data["alert.volume"] == 35
assert "spawn.star" not in app.ui_state.data
app.alert_sound.set_volume(0)
assert app.alert_sound.volume_text.get() == "静音"
app.alert_sound.set_volume(100)
app.ui_state.save()

for name in ("打图", "摆摊", "装备", "梦魇夜叉", "天地", "快捷键", "仓库"):
    app.show(name)
    root.update()

    assert app.pages[name][0].winfo_ismapped()

    if name == "仓库":
        warehouse = app.pages[name][1]
        warehouse.query.set("测试")
        warehouse.show_results()
        assert not warehouse.tree.get_children()
        warehouse.clear_search()
        assert warehouse.query.get() == ""
        # Exercise a full inventory in the disposable Windows profile.
        from io import BytesIO
        with BytesIO() as buf:
            Image.new("RGB", (44, 44), "blue").save(buf, "PNG")
            icon = buf.getvalue()
        db = warehouse.store.db
        with db:
            db.executemany("INSERT INTO kinds VALUES (?,?,?)", [(1, "旧名称", icon), (2, "宝石", icon)])
            slots = [(f"角色{i//400}", i//20 % 20 + 1, i % 20, i % 2 + 1) for i in range(2400)]
            db.executemany("INSERT INTO slots VALUES (?,?,?,?)", slots)
            db.executemany("INSERT INTO slot_images VALUES (?,?,?,?)",
                           [(r, p, s, icon) for r, p, s, _ in slots])
        def unexpected_templates():
            raise AssertionError("Renaming must not reload all templates")
        warehouse.store.templates = unexpected_templates
        warehouse.store.rename(1, "月饼")
        assert len(list(warehouse.store.inventory("角色1 月饼"))) == 200
        warehouse.query.set("角色1 yuebing")
        warehouse.show_results()
        assert len(warehouse.locations) == 200 and warehouse.tree.item("kind:1", "open")
        assert warehouse.tree.item(next(iter(warehouse.locations)), "image")
        warehouse.clear_search()
        assert len(warehouse.locations) == 2400
        warehouse.view_button.invoke()
        assert len(warehouse.roles) == 6
        warehouse.owner_box.current(2)
        warehouse.select_owner(None)
        assert len(warehouse.locations) == 400
        assert int(warehouse.tree.set("kind:1", "count")) == 200
        warehouse.clear_search()
        assert int(warehouse.tree.set("kind:1", "owner5")) == 200
        warehouse.view_button.invoke()
        assert len(warehouse.tree.get_children("kind:1")) == 1200
        del warehouse.store.templates
        warehouse.store.db.close()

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

            row.event_generate(
                "<ButtonPress-1>", x=10, y=10
            )

            row.event_generate(
                "<ButtonRelease-1>", x=10, y=10
            )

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
        assert yacha.monitor_control is app.monitor_control
        assert yacha.alert_sound is app.alert_sound
        assert app.monitor_control.shortcut == "Shift+S"
        assert "Shift+S" in yacha.monitor_hint.cget("text")
        assert not app.monitor_control.bound

        if name == "梦魇夜叉":
            from mhxy.notice import Notices

            assert Notices(None).phrase.size
            assert yacha.chat.get()

        if name == "天地":
            from mhxy.tiandi import Tiandi

            assert Tiandi().glyphs["di"].shape == (16, 16)
            from mhxy.spawn_ui import SKY, DISHA, STAR, KING

            assert yacha.spawns is app.spawns
            assert app.spawns.scene_filters() == (False, False, True)
            assert len(yacha.options) == 2
            # Set variables directly to avoid starting live announcement OCR.
            for kind in (STAR, KING):
                app.spawns.flags[kind].set(True)
            assert yacha.spawns.scene_filters() == (False, False, True)
            for control, kind in zip(yacha.options, (SKY, DISHA)):
                assert str(control.cget("variable")) == str(app.spawns.flags[kind])
                app.spawns.flags[kind].set(True)
            assert yacha.spawns.scene_filters() == (True, True, True)
            for flag in app.spawns.flags.values():
                flag.set(False)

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

print("OCR tests passed", flush=True)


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


# Installer and restart tests.
# Use mkdtemp for compatibility with older Python versions.

archive = Path("../../MHXY-Win7-x64.zip").resolve()

tmp = tempfile.mkdtemp(dir=".")

try:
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

    # Seed a non-home page to verify persistence across the installer restart.
    state_file = Path(smoke_profile.name) / "MHXY/ui_state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps({"schema_version": 1,
                                      "values": {"active_page": "hotkeys"}}),
                          encoding="utf8")

    entry = work / "MHXY/app.pyw"

    probe = textwrap.dedent("""
        import ctypes
        import time
        import traceback

        probe_deadline = time.monotonic() + 70
        last_status = None

        def probe_restart():
            global last_status
            try:
                admin = bool(
                    ctypes.windll.shell32.IsUserAnAdmin()
                )

                page = app.active

                hot_page = app.pages.get("快捷键")
                hot = hot_page[1] if hot_page else None
                mode = hot.update_mode() if hot else None
                hwnd = getattr(hot, "hwnd", None)

                status = (f"admin={admin}, page={page!r}, hotkey_mode={mode!r}, "
                          f"hwnd={hwnd}, cleanup_pending={bool(update_work and Path(update_work).exists())}")
                if status != last_status:
                    (base / "restart-status.txt").write_text(status, encoding="utf8")
                    last_status = status

                # Keep the application alive while its cleanup thread waits for the installer.
                if admin and page == "快捷键" and mode == "on" and update_work and not Path(update_work).exists():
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
                    f"hwnd={hwnd}, cleanup_pending={bool(update_work and Path(update_work).exists())}"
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
    # Set the profile explicitly in the restarted process, including runas.
    startup = "    app = Assistant(root)"
    assert source.count(startup) == 1
    source = source.replace(startup,
        "    os.environ[\"APPDATA\"] = " + repr(smoke_profile.name) + "\n" + startup, 1)

    # Match the complete mainloop line, including indentation.
    # Preserve the surrounding try/except block.

    pattern = r"^([ \t]*)root\.mainloop\(\)[ \t]*$"

    matches = list(
        re.finditer(pattern, source, flags=re.MULTILINE)
    )

    assert len(matches) == 1, (
        f"Expected exactly one root.mainloop() line, "
        f"found {len(matches)}"
    )

    match = matches[0]
    indentation = match.group(1)

    replacement = textwrap.indent(
        probe,
        indentation
    )

    source = (
        source[:match.start()]
        + replacement
        + source[match.end():]
    )

    print(
        f"Restart probe indentation: {indentation!r}",
        flush=True
    )

    # Validate the generated entry point before writing it.

    try:
        compile(source, str(entry), "exec")

    except SyntaxError as exc:
        lines = source.splitlines()
        line_number = exc.lineno or 1

        start = max(0, line_number - 6)
        end = min(len(lines), line_number + 5)

        print(
            "Generated app.pyw syntax error:",
            flush=True
        )

        for index in range(start, end):
            marker = ">>" if index + 1 == line_number else "  "

            print(
                f"{marker} {index + 1:4}: {lines[index]!r}",
                flush=True
            )

        raise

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
        env=dict(os.environ, MHXY_INSTALLER_TEST="1"),
        check=True,
        timeout=20
    )

    print(
        "Waiting for installer startup handshake...",
        flush=True
    )

    deadline = time.monotonic() + 125
    while work.exists():
        for report in (work / "installer-error.txt", base / "restart-error.txt"):
            if report.is_file():
                raise AssertionError(report.read_text(encoding="utf8"))
        if time.monotonic() >= deadline:
            markers = [name for name in ("waiting", "ready", "done") if (work / name).exists()]
            status_file = base / "restart-status.txt"
            status = status_file.read_text(encoding="utf8") if status_file.is_file() else "no probe status received"
            raise AssertionError(f"Installer timeout: markers={markers}, remaining={list(work.glob('*'))}, probe={status}")
        time.sleep(.25)

    assert (
        (base / update.VERSION).read_text().strip()
        == app.updates.current
    )

    assert (base / "keep.txt").read_text() == "keep"

    print(
        "Installer handshake completed",
        flush=True
    )

    print(
        "Waiting for admin restart and hotkey restoration...",
        flush=True
    )

    ok_file = base / "restart-ok"
    error_file = base / "restart-error.txt"

    # Allow the child probe to reach its own 70-second deadline.
    deadline = time.monotonic() + 85

    while time.monotonic() < deadline:
        if ok_file.is_file() or error_file.is_file():
            break

        time.sleep(.25)

    if error_file.is_file():
        raise AssertionError(
            error_file.read_text(encoding="utf8")
        )

    status_file = base / "restart-status.txt"
    assert ok_file.is_file(), (
        "Admin restart or background hotkey restore timed out; last probe: "
        + (status_file.read_text(encoding="utf8") if status_file.is_file()
           else "no probe status received")
    )

    print(
        "Admin restart and background hotkey restoration passed",
        flush=True
    )

    print(
        "Installer restart smoke test passed",
        flush=True
    )

finally:
    # Retry cleanup while Windows releases loaded DLLs.
    # Do not mask the original test exception.

    cleanup_deadline = time.monotonic() + 15

    while True:
        try:
            shutil.rmtree(tmp)
            break

        except FileNotFoundError:
            break

        except OSError as exc:
            if time.monotonic() >= cleanup_deadline:
                print(
                    f"WARNING: Temporary directory cleanup failed: {exc}",
                    flush=True
                )
                break

            time.sleep(.25)

print("All smoke tests passed", flush=True)
