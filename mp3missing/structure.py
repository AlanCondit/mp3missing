"""Describe the folder layout of an archived MP3 library.

This walks names only. It does not open audio headers, and it does not
change any files. The usual layout is Artist / Album / track.mp3.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from mp3missing.scan import is_audio_filename

# Artist / Album / track.mp3 is three parts under the archive root.
EXPECTED_AUDIO_DEPTH = 3
SAMPLE_LIMIT = 20


@dataclass
class ArtistSummary:
    albums: set[str] = field(default_factory=set)
    audio_files: int = 0


@dataclass
class StructureReport:
    root: Path
    top_level_folders: list[str]
    artist_summaries: dict[str, ArtistSummary]
    audio_files: int
    mp3_files: int
    m4a_files: int
    other_files: int
    sidecar_files: int
    empty_folders: int
    layout_counts: Counter[str]
    unexpected_audio: list[Path]
    unreadable: list[tuple[Path, str]]
    max_depth: int


def analyze_archive(root: Path) -> StructureReport:
    """Walk ``root`` and summarise how the archive is organised."""

    top_level_folders: list[str] = []
    artist_summaries: dict[str, ArtistSummary] = defaultdict(ArtistSummary)
    layout_counts: Counter[str] = Counter()
    unexpected_audio: list[Path] = []
    unreadable: list[tuple[Path, str]] = []
    audio_files = 0
    mp3_files = 0
    m4a_files = 0
    other_files = 0
    sidecar_files = 0
    empty_folders = 0
    max_depth = 0

    def onerror(err: OSError) -> None:
        unreadable.append((Path(err.filename or root), err.strerror or str(err)))

    print(f"archive: reading structure of {root}", file=sys.stderr, flush=True)
    seen_audio = 0

    for dirpath, dirnames, filenames in os.walk(root, onerror=onerror):
        current = Path(dirpath)
        relative = current.relative_to(root)
        depth = 0 if relative == Path(".") else len(relative.parts)
        max_depth = max(max_depth, depth)

        dirnames.sort(key=str.casefold)
        if depth == 0:
            top_level_folders = list(dirnames)

        if not dirnames and not filenames:
            empty_folders += 1

        for name in filenames:
            path = current / name
            if name.startswith("._"):
                sidecar_files += 1
                continue
            if not is_audio_filename(name):
                other_files += 1
                continue

            seen_audio += 1
            audio_files += 1
            if name.casefold().endswith(".mp3"):
                mp3_files += 1
            else:
                m4a_files += 1
            if seen_audio == 1 or seen_audio % 25 == 0:
                print(f"archive: {seen_audio} — {name}", file=sys.stderr, flush=True)

            parts = path.relative_to(root).parts
            layout = _layout_name(parts)
            layout_counts[layout] += 1
            if layout != "Artist/Album/track":
                unexpected_audio.append(path)

            if len(parts) >= 1:
                artist = parts[0] if len(parts) >= 2 else "(archive root)"
                summary = artist_summaries[artist]
                summary.audio_files += 1
                if len(parts) >= 3:
                    summary.albums.add(parts[1])

    print(
        f"archive: finished, {audio_files} audio files",
        file=sys.stderr,
        flush=True,
    )
    unexpected_audio.sort(key=lambda path: str(path).casefold())
    return StructureReport(
        root=root,
        top_level_folders=top_level_folders,
        artist_summaries=dict(artist_summaries),
        audio_files=audio_files,
        mp3_files=mp3_files,
        m4a_files=m4a_files,
        other_files=other_files,
        sidecar_files=sidecar_files,
        empty_folders=empty_folders,
        layout_counts=layout_counts,
        unexpected_audio=unexpected_audio,
        unreadable=unreadable,
        max_depth=max_depth,
    )


def render_structure_report(report: StructureReport) -> str:
    """Turn a structure report into a terminal listing."""

    lines = [
        f"Archive structure: {report.root}",
        "",
        f"Top-level folders: {len(report.top_level_folders)}",
        f"Audio files:       {report.audio_files}",
        f"  mp3:             {report.mp3_files}",
        f"  m4a:             {report.m4a_files}",
        f"Other files:       {report.other_files}",
        f"AppleDouble files: {report.sidecar_files}",
        f"Empty folders:     {report.empty_folders}",
        f"Deepest folder:    {report.max_depth} level(s) under the archive root",
        "",
        "Layout of audio files:",
    ]

    if report.audio_files == 0:
        lines.append("  (none)")
    else:
        for layout, count in _sorted_layouts(report.layout_counts):
            lines.append(f"  {layout}: {count}")

    lines.extend(["", "Artists (top-level folders with audio):"])
    artist_rows = _artist_rows(report)
    if not artist_rows:
        lines.append("  (none)")
    else:
        shown = artist_rows[:SAMPLE_LIMIT]
        for artist, albums, tracks in shown:
            lines.append(f"  {artist} — {albums} album(s), {tracks} track(s)")
        extra = len(artist_rows) - len(shown)
        if extra > 0:
            lines.append(f"  ... and {extra} more")

    lines.extend(["", "Audio files outside Artist/Album/track:"])
    if not report.unexpected_audio:
        lines.append("  (none)")
    else:
        shown_paths = report.unexpected_audio[:SAMPLE_LIMIT]
        for path in shown_paths:
            lines.append(f"  {path.relative_to(report.root)}")
        extra = len(report.unexpected_audio) - len(shown_paths)
        if extra > 0:
            lines.append(f"  ... and {extra} more")

    if report.unreadable:
        lines.extend(["", "Folders that could not be read:"])
        for path, reason in report.unreadable[:SAMPLE_LIMIT]:
            lines.append(f"  {path}: {reason}")
        extra = len(report.unreadable) - SAMPLE_LIMIT
        if extra > 0:
            lines.append(f"  ... and {extra} more")

    lines.append("")
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="mp3missing.structure",
        description=(
            "Analyse the folder structure of an archived MP3 library. "
            "Reads names only. Does not open audio files or change anything."
        ),
    )
    parser.add_argument(
        "archive",
        help="archive library folder (read only)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stderr.reconfigure(line_buffering=True)
    except (AttributeError, OSError):
        pass

    args = parse_args(argv)
    archive = Path(args.archive).expanduser().absolute()
    print(f"archive: checking folder {archive}", file=sys.stderr, flush=True)
    try:
        exists = archive.exists()
        is_dir = archive.is_dir() if exists else False
    except OSError as exc:
        print(f"error: archive folder could not be read: {exc}", file=sys.stderr)
        return 2
    if not exists:
        print(f"error: archive folder does not exist: {archive}", file=sys.stderr)
        return 2
    if not is_dir:
        print(f"error: archive path is not a folder: {archive}", file=sys.stderr)
        return 2

    report = analyze_archive(archive)
    sys.stdout.write(render_structure_report(report))
    return 0


def _layout_name(parts: tuple[str, ...]) -> str:
    depth = len(parts)
    if depth == 1:
        return "track in archive root"
    if depth == 2:
        return "Artist/track"
    if depth == EXPECTED_AUDIO_DEPTH:
        return "Artist/Album/track"
    return "deeper than Artist/Album/track"


def _sorted_layouts(counts: Counter[str]) -> list[tuple[str, int]]:
    order = [
        "Artist/Album/track",
        "Artist/track",
        "track in archive root",
        "deeper than Artist/Album/track",
    ]
    rows = [(name, counts[name]) for name in order if counts[name]]
    extras = sorted(
        ((name, count) for name, count in counts.items() if name not in order),
        key=lambda item: item[0].casefold(),
    )
    return rows + extras


def _artist_rows(report: StructureReport) -> list[tuple[str, int, int]]:
    rows = [
        (artist, len(summary.albums), summary.audio_files)
        for artist, summary in report.artist_summaries.items()
    ]
    rows.sort(key=lambda item: item[0].casefold())
    return rows


if __name__ == "__main__":
    raise SystemExit(main())
