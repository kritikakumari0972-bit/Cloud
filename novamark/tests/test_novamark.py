import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
import novamark  # noqa: E402


class NovaMarkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "sample.png"
        Image.new("RGB", (320, 240), (30, 80, 140)).save(self.source)

    def tearDown(self):
        self.temp.cleanup()

    def test_text_watermark_produces_same_dimensions(self):
        args = novamark.parse_args([str(self.source), "--text", "© {year} Test"])
        mark = novamark.build_mark((320, 240), args, self.source.name)
        self.assertGreater(mark.width, 0)
        self.assertGreater(mark.height, 0)
        output = novamark.apply_mark(Image.open(self.source), mark, args)
        self.assertEqual(output.size, (320, 240))

    def test_logo_and_text_can_be_combined(self):
        logo = self.root / "logo.png"
        Image.new("RGBA", (100, 50), (255, 0, 0, 180)).save(logo)
        args = novamark.parse_args([
            str(self.source), "--logo", str(logo), "--text", "example.test",
        ])
        mark = novamark.build_mark((320, 240), args, self.source.name)
        self.assertGreater(mark.width, 0)
        self.assertGreater(mark.height, 0)

    def test_directory_output_defaults_to_sibling_folder(self):
        source_dir = self.root / "photos"
        source_dir.mkdir()
        image = source_dir / "one.png"
        Image.new("RGB", (40, 40), "blue").save(image)
        output = novamark.output_for_file(image, None, source_dir, False)
        self.assertEqual(output, self.root / "photos-watermarked" / "one.png")

    def test_refuses_existing_output_without_overwrite(self):
        destination = self.root / "sample-watermarked.png"
        destination.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            novamark.output_for_file(self.source, None, None, False)


if __name__ == "__main__":
    unittest.main()
