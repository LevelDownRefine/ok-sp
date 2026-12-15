"""Optional end-to-end OCR smoke over a fixed synthetic image; not production OCR."""
from pathlib import Path
import shutil
import tempfile
import unittest

from src.daily import READY, UNKNOWN, observe
from tools.signin_synthetic_window import read_with_tesseract


class FixedImageSignInTest(unittest.TestCase):
    def test_synthetic_image_to_observation(self):
        binary = shutil.which('tesseract')
        font = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
        if not binary or not Path(font).is_file():
            self.skipTest('optional cloud OCR fixture (Tesseract and DejaVu Sans)')
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            self.skipTest('optional cloud OCR fixture (Pillow)')
        width, height = 1920, 1080
        for claimant, expected in ((1, READY), (None, UNKNOWN)):
            with self.subTest(claimant=claimant):
                image = Image.new('RGB', (width, height), '#283038')
                draw = ImageDraw.Draw(image)
                face = ImageFont.truetype(font, 28)

                def put(label, x, y):
                    draw.text((round(x*width), round(y*height)), label, fill='white', font=face, anchor='mm')

                put('City Events', .08, .064)
                put('Opening Sign In', .1, .3)
                put('Opening Sign In', .92, .18)
                # Fixture geometry independent of the recognizer's constants.
                for day, x in enumerate((.324, .425, .525, .625, .725, .826, .928), 1):
                    put(f'Day {day:02d}', x, .564)
                    put('Claim' if day == claimant else 'Sign In', x, .876)
                with tempfile.TemporaryDirectory() as folder:
                    fixture = Path(folder) / 'synthetic.png'
                    image.save(fixture)
                    boxes = list(read_with_tesseract(binary, fixture))
                result = observe(boxes, width, height)
                self.assertEqual(result.page, '开幕签到')
                self.assertEqual(result.items[0].state, expected)
