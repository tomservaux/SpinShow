from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
from library import Library, read_json, write_json
from publication import active_publication, live_backup, publish_show
from show_archive import matching_save


class FilePublishTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = Library(self.root / "Shows")
        self.paths = []
        for name in ("red", "blue", "green"):
            path = self.root / (name + ".png")
            Image.new("RGB", (72, 72), name).save(path)
            self.paths.append(str(path))
        self.old = [("Old", b"87654321", 2)]
        self.lib.retain(self.paths[2], self.old[0][1], label="Old")
        self.rows = [
            [self.paths[0], [2, 0, 0, 0.5], None],
            [self.paths[1], [2, 0, 0, 0], None],
            [self.paths[2], [5, 0, 0, 0], None],
        ]
        self.project = dict(
            name="Demo", fit=0, padding="clear", snap=0.25, items=self.rows
        )
        self.items = [(p, *t) for p, t, _ in self.rows]

    def test_separate_files_and_backup(self):
        live = []
        payloads = []
        progress = []

        def upload(path, seconds, fit, name, **kwargs):
            self.assertEqual(kwargs["expected"], live or self.old)
            if not live:
                self.assertEqual(len(self.lib.saved_paths()), 2)
                self.assertEqual(len(list(path.parent.glob("*.frames"))), 3)
                self.assertIsNotNone(kwargs["removing"])
            else:
                self.assertIsNone(kwargs["removing"])
            binary, header, kind = kwargs["payload"]
            self.assertTrue(binary.stat().st_size)
            with Image.open(binary) as frame:
                frame.load()
                if not live:
                    import json

                    self.assertEqual(
                        json.loads(frame.info["comment"]), {"display_name": "Café"}
                    )
                else:
                    self.assertNotIn("comment", frame.info)
            payloads.append((kind, struct.unpack_from("<II", header, 36)))
            live.append((name, f"{len(live) + 1:08}".encode(), round(seconds)))
            return live.copy(), None

        with (
            patch("publication.upload", side_effect=upload),
            patch("publication.select_item", return_value=(0, 1)) as start,
        ):
            result = publish_show(
                self.lib,
                self.project,
                self.items,
                self.root,
                self.old,
                lambda p, _: progress.append(p),
                replace=True,
                display_name="Café",
                expected_state=(0, 1),
            )
        self.assertEqual(result[0], live)
        self.assertEqual([e[0] for e in live], ["001 red", "002 blue", "003 green"])
        self.assertEqual(
            payloads, [(2, (50000, 40)), (2, (50000, 30)), (0, (5000000, 1))]
        )
        start.assert_called_once_with(0, live, 1)
        self.assertEqual(progress, sorted(set(progress)))
        self.assertEqual(progress[-1], 100)
        saved = matching_save(self.lib, self.project)
        self.assertTrue(saved.is_file())
        self.assertTrue(self.lib.matches(self.old))
        self.assertEqual(live_backup(self.lib, live, (0, 2), "Fan")[1], saved)
        self.assertEqual(
            live_backup(self.lib, self.old, (0, 1), "Fan")[1],
            self.lib.matches(self.old)[0][1],
        )
        for p in self.paths:
            Path(p).unlink()
        recovered = read_json(active_publication(self.lib, live, (0, 2)))
        self.assertEqual(recovered["snap"], 0.25)
        for row, orig in zip(recovered["items"], self.rows):
            self.assertTrue(Path(row[0]).is_file())
            self.assertEqual(row[1:], orig[1:])
        self.assertIsNone(active_publication(self.lib, live[::-1], (0, 1)))
        self.assertEqual(len(self.lib.saved_paths()), 2)

    def test_failure_before_removal(self):
        with (
            patch("publication.upload") as up,
            patch("publication.prepare", side_effect=OSError("disk full")),
        ):
            with self.assertRaises(OSError):
                publish_show(
                    self.lib,
                    self.project,
                    self.items,
                    self.root,
                    self.old,
                    replace=True,
                    expected_state=(0, 1),
                )
            up.assert_not_called()
        self.assertEqual(len(self.lib.saved_paths()), 2)

    def test_existing_save_reused(self):
        saved = self.lib.shows / "Existing.fanstudio"
        write_json(saved, self.project)
        self.assertEqual(matching_save(self.lib, self.project), saved)
        with (
            patch("publication.copy_show") as copy,
            patch("publication.build", side_effect=RuntimeError("stop")),
        ):
            with self.assertRaises(RuntimeError):
                publish_show(self.lib, self.project, self.items, self.root, [])
            copy.assert_not_called()
        self.rows[0][1][0] = 3
        self.assertIsNone(matching_save(self.lib, self.project))

    def test_layered_publish(self):
        from packages import load_saved
        from composition import sequence_item
        from motion import ROTATE, defaults

        layer = [
            self.paths[1],
            [0, 0.5, 0, 0, 0, 0, 0, ROTATE, 0, 0, 0, 15, *defaults(18), *defaults(1)],
            None,
        ]
        project = dict(
            self.project,
            items=[[self.paths[0], [1, 0, 0, 0], None]],
            layers=[[layer]],
            backgrounds=["#123456"],
        )
        items = [sequence_item(self.paths[0], [1, 0, 0, 0], [layer], "#123456")]

        def send(path, seconds, fit, title, **kwargs):
            self.assertEqual(kwargs["payload"][2], 2)
            return [(title, b"12345678", 1)], None

        with (
            patch("publication.upload", side_effect=send),
            patch("publication.select_item", return_value=(1, 1)),
        ):
            result = publish_show(self.lib, project, items, self.root, [])
        saved = matching_save(self.lib, project)
        self.assertEqual(saved.suffix, ".spinshow")
        doc = load_saved(saved, self.lib)
        self.assertEqual(doc["backgrounds"], ["#123456"])
        self.assertEqual(doc["layers"][0][0][1], layer[1])
        self.assertTrue(Path(doc["layers"][0][0][0]).is_file())
        self.assertEqual(
            read_json(active_publication(self.lib, *result))["layers"], doc["layers"]
        )

    def test_mixed_formats(self):
        from timeline import build

        movie = str(
            build([self.items[-1][:1] + (1, 0, 0, 0)], True, self.root / "movie.mp4")
        )
        gif = self.root / "two.gif"
        Image.new("RGB", (72, 72), "red").save(
            gif,
            save_all=True,
            append_images=[Image.new("RGB", (72, 72), "blue")],
            duration=250,
            loop=0,
        )
        rows = [
            [str(gif), [1, 0, 0, 0], None],
            [movie, [1, 0, 0, 0], None],
            [self.paths[0], [1.75, 0, 0, 0], None],
        ]
        project = dict(self.project, items=rows)
        kinds = []

        def send(path, seconds, fit, title, **kwargs):
            kinds.append(kwargs["payload"][2])
            return kwargs["expected"] + [
                (title, f"{len(kinds):08}".encode(), round(seconds))
            ], None

        with (
            patch("publication.upload", side_effect=send),
            patch("publication.select_item", return_value=(0, 1)),
        ):
            result = publish_show(
                self.lib,
                project,
                [(p, *timing) for p, timing, _ in rows],
                self.root,
                [],
            )
        self.assertEqual(kinds, [2, 2, 0])
        local = read_json(active_publication(self.lib, *result))
        for row, orig in zip(local["items"], rows):
            self.assertEqual(Path(row[0]).read_bytes(), Path(orig[0]).read_bytes())

    def test_incremental_publish(self):
        from publication import publish_inputs, project_sequence, publication_path
        from copy import deepcopy
        from timeline import build

        live = []
        serial = 0

        def append(path, seconds, fit, name, **kwargs):
            nonlocal serial
            self.assertEqual(kwargs["expected"], live)
            if kwargs["removing"]:
                del live[kwargs["keep"] :]
            serial += 1
            live.append((name, f"{serial:08}".encode(), round(seconds)))
            return live.copy(), None

        def trim(entries, state, keep, report):
            self.assertEqual(entries, live)
            del live[keep:]
            return live.copy()

        def run(project, expected, sent):
            keep, _ = publish_inputs(self.lib, project, live, "Fan")
            self.assertEqual(keep, expected)
            with (
                patch("publication.upload", side_effect=append) as up,
                patch("publication.trim_playlist", side_effect=trim),
                patch("publication.select_item", return_value=(0, 1)),
                patch("publication.build", wraps=build) as render,
            ):
                result = publish_show(
                    self.lib,
                    project,
                    project_sequence(self.lib, project),
                    self.root,
                    live.copy(),
                    replace=bool(live),
                    display_name="Fan",
                    expected_state=(0, 1) if live else None,
                    reviewed_keep=keep,
                )
                self.assertEqual(up.call_count, sent)
                self.assertEqual(render.call_count, sent)
                self.assertEqual(result[0], live)
                self.assertEqual(len(live), len(project["items"]))

        doc = deepcopy(self.project)
        doc["items"][0][1][3] = 0
        run(doc, 0, 3)
        initial = live.copy()
        record = publication_path(self.lib, live[0][1]).with_suffix(".playlist.json")
        legacy = read_json(record)
        legacy.pop("inputs_v1")
        write_json(record, legacy)
        doc["items"].append([self.paths[0], [3.0, 0.0, 0.0, 0.0], None])
        run(doc, 3, 1)
        self.assertEqual(live[:3], initial)
        run(doc, 4, 0)
        doc["items"][2][1][0] = 7
        run(doc, 2, 2)
        self.assertEqual(live[:2], initial[:2])
        doc["items"].pop()
        run(doc, 3, 0)
        Image.new("RGB", (72, 72), "yellow").save(self.paths[1])
        run(doc, 1, 2)
        self.assertEqual(publish_inputs(self.lib, doc, live[::-1], "Fan")[0], 0)
        doc["items"][0][1][3] = 0.5
        run(doc, 0, 3)
        doc["items"][1][1][0] = 9
        self.assertEqual(publish_inputs(self.lib, doc, live, "Fan")[0], 0)
        with (
            patch("publication.upload") as up,
            self.assertRaisesRegex(ValueError, "changed since review"),
        ):
            publish_show(
                self.lib,
                doc,
                project_sequence(self.lib, doc),
                self.root,
                live.copy(),
                replace=True,
                display_name="Fan",
                expected_state=(0, 1),
                reviewed_keep=2,
            )
        up.assert_not_called()

    def test_trim_protects_first_files(self):
        from transfer import trim_playlist
        from display import packet

        live = [(n, f"{i:08}".encode(), 4) for i, n in enumerate("ABCD")]
        with patch("transfer.Display") as device:
            fan = device.return_value.__enter__.return_value
            fan.params = bytearray(76)
            struct.pack_into("<HHH", fan.params, 70, 638, 672, 672)
            fan.playback.return_value = (0, 1)
            fan.receive.return_value = b"\x00"
            fan.playlist.side_effect = [live[::-1], live, live, live[:3], live[:2]]
            with self.assertRaisesRegex(ValueError, "playlist changed"):
                trim_playlist(live, (0, 1), 2, lambda *_: None)
            fan.s.sendall.assert_not_called()
            self.assertEqual(trim_playlist(live, (0, 1), 2, lambda *_: None), live[:2])
            self.assertEqual(
                [args[0][0] for args in fan.s.sendall.call_args_list],
                [packet(50, bytes([0, i])) for i in (4, 3)],
            )
