import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import bot
import mappa

PAGE = """var mapLinksCoords = [7561,7562];
var mapTownsCoords1 = new Array(7561);var mapTownsCoords2 = new Array();
var mapTownsCoords3 = new Array();"""


def tile(color):
    output = io.BytesIO()
    Image.new("RGB", (512, 512), color).save(output, "PNG")
    return output.getvalue()


class ComposeTest(unittest.TestCase):
    def test_cells(self):
        self.assertEqual(mappa.cell_center(25 * 300 + 60), (40, 40))
        self.assertEqual(mappa.cell_center(26 * 300 + 62), (200, 120))

    def test_whole_map_tiles(self):
        numbers = mappa.tile_numbers(mappa.AREAS["regni"])
        self.assertEqual((len(numbers), numbers[-1]), (110, (9, 10)))

    def test_tiles_and_overlay(self):
        area = mappa.Area(6, (0, 0, 1024, 512), True)
        data = mappa.compose(
            area, {(0, 0): tile("red"), (1, 0): tile("blue")}, PAGE
        )
        image = Image.open(io.BytesIO(data))
        self.assertEqual(image.size, (1024, 512))
        self.assertGreater(image.getpixel((300, 300))[0], 200)
        self.assertGreater(image.getpixel((800, 300))[2], 200)
        self.assertGreater(image.getpixel((120, 40))[1], 150)

    def test_changed_page(self):
        with self.assertRaises(mappa.MapError):
            mappa.parse_coords("<html></html>", "mapLinksCoords")


class CacheTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name, "mappe")
        for name, value in (("FOLDER", self.folder), ("_build", mock.AsyncMock())):
            patch = mock.patch.object(mappa, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        mappa._build.return_value = b"nuova"

    async def test_built_once_then_refreshed(self):
        path = await mappa.get_map(None, "italia")
        await mappa.get_map(None, "italia")
        self.assertEqual(mappa._build.await_count, 1)
        os.utime(path, (0, 0))
        await mappa.get_map(None, "italia")
        self.assertEqual(mappa._build.await_count, 2)

    async def test_old_map_is_kept_when_site_is_down(self):
        path = await mappa.get_map(None, "italia")
        os.utime(path, (0, 0))
        mappa._build.side_effect = TimeoutError
        self.assertEqual((await mappa.get_map(None, "italia")).read_bytes(), b"nuova")
        with self.assertRaises(mappa.MapError):
            await mappa.get_map(None, "regni")


class CommandTest(unittest.IsolatedAsyncioTestCase):
    async def send(self, allowed=True, **arguments):
        ctx = mock.MagicMock()
        ctx.send = mock.AsyncMock()
        ctx.channel.permissions_for.return_value.attach_files = allowed
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "x.jpg")
            path.write_bytes(b"x")
            get_map = mock.AsyncMock(return_value=path)
            with mock.patch.object(mappa, "get_map", get_map):
                await bot.mappa.callback(ctx, **arguments)
            call = ctx.send.call_args
            if "file" in call.kwargs:
                call.kwargs["file"].close()
        self.assertIn("https://kralstvata.com/?t=map", call.args[0])
        return get_map, call

    async def test_image_and_source(self):
        get_map, call = await self.send()
        self.assertEqual(get_map.call_args.args[1], "regni")
        self.assertIn("file", call.kwargs)
        get_map, _ = await self.send(zona="Italia")
        self.assertEqual(get_map.call_args.args[1], "italia")

    async def test_unknown_area_or_missing_permission(self):
        for arguments in ({"zona": "luna"}, {"allowed": False}):
            get_map, call = await self.send(**arguments)
            get_map.assert_not_called()
            self.assertNotIn("file", call.kwargs)


if __name__ == "__main__":
    unittest.main()
