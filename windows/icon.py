"""Draw the app's folded map and location pin at Windows icon sizes."""
from pathlib import Path
from PIL import Image, ImageDraw

im = Image.new("RGBA", (256, 256))
d = ImageDraw.Draw(im)
d.rounded_rectangle((4, 4, 252, 252), radius=55, fill="#12394a")
d.polygon([(36, 78), (96, 56), (96, 188), (36, 210)], fill="#bbecdb")
d.polygon([(96, 56), (156, 78), (156, 210), (96, 188)], fill="#65b9af")
d.polygon([(156, 78), (218, 56), (218, 188), (156, 210)], fill="#e1f4df")
d.line([(42, 175), (96, 142), (156, 163), (213, 129)], fill="#ffffff", width=9)
d.polygon([(93, 94), (164, 94), (129, 150)], fill="#f4ac37")
d.ellipse((89, 34, 168, 114), fill="#f4ac37")
d.ellipse((114, 59, 143, 88), fill="#12394a")
im.save(Path(__file__).with_name("assistant.ico"), sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
