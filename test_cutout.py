from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from PIL import Image, ImageDraw
from cutout import cutouts


class CutoutTests(TestCase):
    def remove(self, im):
        with TemporaryDirectory() as tmp, patch("cutout.session") as session:
            path = Path(tmp) / "source.png"
            im.save(path)
            session.return_value.predict.return_value = [Image.new("L", im.size, 255)]
            return cutouts(path)

    def test_enclosed_background(self):
        im = Image.new("RGBA", (60, 60), "white")
        draw = ImageDraw.Draw(im)
        draw.rectangle((8, 8, 52, 52), outline="red", width=6)
        draw.rectangle((20, 20, 40, 40), outline="blue", width=3)
        im.putpixel((25, 25), (250, 250, 250, 255))
        im.putpixel((26, 25), (21, 75, 120, 127))
        im.putpixel((27, 25), (1, 2, 3, 0))
        choices = self.remove(im)
        result = choices["Solid background"]
        for xy in [(0, 0), (15, 15), (30, 30), (25, 25), (27, 25)]:
            self.assertEqual(result.getpixel(xy)[3], 0)
        for xy in [(10, 10), (20, 20), (26, 25)]:
            self.assertEqual(result.getpixel(xy), im.getpixel(xy))
        self.assertEqual(choices["Subject"].getpixel((30, 30))[3], 255)

    def test_transparent_padding(self):
        im = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
        draw = ImageDraw.Draw(im)
        draw.rectangle((5, 5, 55, 55), fill="yellow")
        draw.ellipse((12, 12, 48, 48), outline="black", width=6)
        result = self.remove(im)["Solid background"]
        self.assertEqual(result.getpixel((30, 30))[3], 0)
        self.assertEqual(result.getpixel((30, 15))[3], 255)
