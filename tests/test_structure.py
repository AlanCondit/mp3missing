"""Archive folder layout: Artist/Album/track and the files that sit elsewhere."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mp3missing.structure import analyze_archive, main, render_structure_report


class AnalyzeArchiveTests(unittest.TestCase):
    def test_artist_album_track_layout_is_counted(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _touch(root / "Autechre" / "LP5" / "Acroyear2.mp3")
            _touch(root / "Autechre" / "LP5" / "Rae.mp3")
            _touch(root / "Radiohead" / "OK Computer" / "Airbag.m4a")
            (root / "Radiohead" / "OK Computer" / "cover.jpg").write_bytes(b"jpeg")
            (root / "Autechre" / "LP5" / "._Acroyear2.mp3").write_bytes(b"sidecar")

            report = analyze_archive(root)

        self.assertEqual(report.top_level_folders, ["Autechre", "Radiohead"])
        self.assertEqual(report.audio_files, 3)
        self.assertEqual(report.mp3_files, 2)
        self.assertEqual(report.m4a_files, 1)
        self.assertEqual(report.other_files, 1)
        self.assertEqual(report.sidecar_files, 1)
        self.assertEqual(report.layout_counts["Artist/Album/track"], 3)
        self.assertEqual(report.unexpected_audio, [])
        self.assertEqual(len(report.artist_summaries["Autechre"].albums), 1)
        self.assertEqual(report.artist_summaries["Autechre"].audio_files, 2)
        self.assertEqual(report.artist_summaries["Radiohead"].audio_files, 1)

    def test_files_outside_artist_album_track_are_listed(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _touch(root / "loose.mp3")
            _touch(root / "Autechre" / "single.mp3")
            _touch(root / "Autechre" / "LP5" / "CD1" / "nested.mp3")
            _touch(root / "Autechre" / "LP5" / "ok.mp3")
            (root / "empty-folder").mkdir()

            report = analyze_archive(root)
            text = render_structure_report(report)

        self.assertEqual(report.layout_counts["track in archive root"], 1)
        self.assertEqual(report.layout_counts["Artist/track"], 1)
        self.assertEqual(report.layout_counts["Artist/Album/track"], 1)
        self.assertEqual(report.layout_counts["deeper than Artist/Album/track"], 1)
        self.assertEqual(report.empty_folders, 1)
        unexpected = [path.relative_to(root).as_posix() for path in report.unexpected_audio]
        self.assertEqual(
            unexpected,
            [
                "Autechre/LP5/CD1/nested.mp3",
                "Autechre/single.mp3",
                "loose.mp3",
            ],
        )
        self.assertIn("Artist/Album/track: 1", text)
        self.assertIn("loose.mp3", text)
        self.assertIn("Autechre — 1 album(s), 3 track(s)", text)

    def test_missing_folder_exits_2(self) -> None:
        missing = Path("/no/such/archive-folder-for-mp3missing")
        self.assertEqual(main([str(missing)]), 2)


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


if __name__ == "__main__":
    unittest.main()
