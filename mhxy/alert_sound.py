"""Software volume for the assistant's own reminder sound only."""
from array import array
from hashlib import sha256
import io
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import ttk
import wave


SOURCE = Path(__file__).with_name("alert.wav")
CACHE = Path(tempfile.gettempdir()) / "MHXY-alert-audio"
MUTED = "当前提醒音量为 0%，已静音"
FAILED = "提示音播放失败，请检查音频设备和安装包"


def valid_volume(value):
    return type(value) is int and 0 <= value <= 100


def attenuate_wave(source, volume):
    """Return a PCM16 WAV copy with sample amplitude scaled to 0-100%."""
    if not valid_volume(volume):
        raise ValueError("提醒音量必须是 0 到 100 的整数")
    with wave.open(io.BytesIO(source), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getcomptype() != "NONE":
            raise ValueError("提醒音需要 16 位 PCM WAV")
        channels, width, rate, count = (wav.getnchannels(), wav.getsampwidth(),
                                        wav.getframerate(), wav.getnframes())
        samples = array("h")
        samples.frombytes(wav.readframes(count))
    if sys.byteorder != "little":
        samples.byteswap()
    for index, sample in enumerate(samples):
        samples[index] = int(round(sample * volume / 100.0))
    if sys.byteorder != "little":
        samples.byteswap()
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(samples.tobytes())
    return output.getvalue()


class AlertSound:
    def __init__(self, root):
        self.root = root
        self.source = SOURCE
        self.volume = tk.DoubleVar(root, value=100.0)
        self.volume_text = tk.StringVar(root, value="100%")
        self.volume.trace_add("write", self.changed)

    def level(self):
        try:
            value = float(self.volume.get())
        except (TypeError, ValueError, tk.TclError):
            value = 100.0
        return max(0, min(100, int(round(value))))

    def changed(self, *_):
        level = self.level()
        self.volume_text.set("静音" if level == 0 else f"{level}%")

    def set_volume(self, value):
        if not valid_volume(value):
            raise ValueError("提醒音量必须是 0 到 100 的整数")
        self.volume.set(float(value))

    def widgets(self, parent, bg):
        box = tk.Frame(parent, bg=bg)
        tk.Label(box, text="提醒音量", bg=bg).pack(side="left")
        ttk.Scale(box, from_=0, to=100, orient="horizontal", length=96,
                  variable=self.volume).pack(side="left", padx=4)
        tk.Label(box, textvariable=self.volume_text, bg=bg, width=5,
                 anchor="w").pack(side="left")
        return box

    def scaled_file(self, volume):
        source = Path(self.source).read_bytes()
        digest = sha256(source).hexdigest()[:12]
        folder = Path(CACHE)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"alert-{digest}-{volume}.wav"
        if path.is_file():
            return path
        data = attenuate_wave(source, volume)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=str(folder), delete=False) as output:
                temporary = Path(output.name)
                output.write(data)
            os.replace(str(temporary), str(path))
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
        return path

    def play(self, fallback=None):
        level = self.level()
        if level == 0:
            return MUTED
        if sys.platform != "win32":
            if fallback:
                fallback()
            return ""
        try:
            import winsound
            path = Path(self.source) if level == 100 else self.scaled_file(level)
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return ""
        except (ImportError, OSError, RuntimeError, ValueError, wave.Error):
            if fallback:
                try:
                    fallback()
                except Exception:
                    pass
            return FAILED
