"""使用 mutagen 写入标签、封面与歌词。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sodamusic.metadata.cover import CoverImage, download_cover_image, extract_cover_urls
from sodamusic.metadata.lyrics import extract_lyrics
from sodamusic.utils import compact_error


@dataclass(frozen=True)
class AudioMetadata:
    title: str
    artists: str
    album: str
    lyrics: str
    cover_urls: tuple[str, ...]


@dataclass(frozen=True)
class MetadataWriteResult:
    cover_embedded: bool = False
    lyrics_embedded: bool = False
    error: str = ""


def audio_metadata_from_record(
    record: dict[str, Any],
    *,
    title: str,
    artists: str,
    album: str,
) -> AudioMetadata:
    """把记录 + 已解析的曲目信息组装成待写入的元数据。"""
    return AudioMetadata(
        title=title,
        artists=artists,
        album=album,
        lyrics=extract_lyrics(record),
        cover_urls=extract_cover_urls(record),
    )


def write_mp4_metadata(path: Path, metadata: AudioMetadata, cover: CoverImage | None) -> tuple[bool, bool]:
    """写入 M4A/MP4 标签，返回 (是否内嵌封面, 是否内嵌歌词)。"""
    from mutagen.mp4 import MP4, MP4Cover

    audio = MP4(path)
    audio["\xa9nam"] = [metadata.title]
    audio["\xa9ART"] = [metadata.artists]
    if metadata.album:
        audio["\xa9alb"] = [metadata.album]
    else:
        audio.pop("\xa9alb", None)
    lyrics_embedded = bool(metadata.lyrics)
    if lyrics_embedded:
        audio["\xa9lyr"] = [metadata.lyrics]
    else:
        audio.pop("\xa9lyr", None)

    cover_embedded = False
    # MP4 的 covr 只支持 JPEG/PNG
    if cover and cover.mime_type in {"image/jpeg", "image/png"}:
        image_format = (
            MP4Cover.FORMAT_PNG if cover.mime_type == "image/png" else MP4Cover.FORMAT_JPEG
        )
        audio["covr"] = [MP4Cover(cover.data, imageformat=image_format)]
        cover_embedded = True
    elif cover:
        audio.pop("covr", None)
    audio.save()
    return cover_embedded, lyrics_embedded


def write_mp3_metadata(path: Path, metadata: AudioMetadata, cover: CoverImage | None) -> tuple[bool, bool]:
    """写入 ID3v2.3 标签。"""
    from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, USLT, ID3NoHeaderError

    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()

    tags.setall("TIT2", [TIT2(encoding=3, text=metadata.title)])
    tags.setall("TPE1", [TPE1(encoding=3, text=metadata.artists)])
    if metadata.album:
        tags.setall("TALB", [TALB(encoding=3, text=metadata.album)])
    else:
        tags.delall("TALB")

    lyrics_embedded = bool(metadata.lyrics)
    tags.delall("USLT")
    if lyrics_embedded:
        tags.add(USLT(encoding=3, lang="und", desc="", text=metadata.lyrics))

    cover_embedded = bool(cover)
    tags.delall("APIC")
    if cover:
        tags.add(
            APIC(
                encoding=3,
                mime=cover.mime_type,
                type=3,
                desc="Cover",
                data=cover.data,
            )
        )

    tags.save(path, v2_version=3)
    return cover_embedded, lyrics_embedded


def write_flac_metadata(path: Path, metadata: AudioMetadata, cover: CoverImage | None) -> tuple[bool, bool]:
    """写入 Vorbis 注释与 FLAC 图片块。"""
    from mutagen.flac import FLAC, Picture

    audio = FLAC(path)
    audio["title"] = [metadata.title]
    audio["artist"] = [metadata.artists]
    if metadata.album:
        audio["album"] = [metadata.album]
    elif "album" in audio:
        del audio["album"]

    lyrics_embedded = bool(metadata.lyrics)
    if lyrics_embedded:
        audio["lyrics"] = [metadata.lyrics]
    elif "lyrics" in audio:
        del audio["lyrics"]

    cover_embedded = bool(cover)
    audio.clear_pictures()
    if cover:
        picture = Picture()
        picture.type = 3
        picture.mime = cover.mime_type
        picture.desc = "Cover"
        picture.data = cover.data
        audio.add_picture(picture)

    audio.save()
    return cover_embedded, lyrics_embedded


def write_audio_metadata(path: Path, extension: str, metadata: AudioMetadata) -> MetadataWriteResult:
    """按扩展名分发写入，并把失败原因收集到返回值而不是抛异常。"""
    cover: CoverImage | None = None
    cover_error = ""
    if metadata.cover_urls:
        cover, cover_error = download_cover_image(metadata.cover_urls)

    normalized_extension = extension.lower()
    try:
        if normalized_extension in {"m4a", "mp4"}:
            cover_embedded, lyrics_embedded = write_mp4_metadata(path, metadata, cover)
        elif normalized_extension == "mp3":
            cover_embedded, lyrics_embedded = write_mp3_metadata(path, metadata, cover)
        elif normalized_extension == "flac":
            cover_embedded, lyrics_embedded = write_flac_metadata(path, metadata, cover)
        else:
            return MetadataWriteResult(error=f"metadata tagging unsupported for .{extension}")
    except ImportError:
        return MetadataWriteResult(
            error="metadata tagging requires mutagen; run python3 -m pip install -r app/requirements.txt"
        )
    except Exception as exc:
        return MetadataWriteResult(error=f"metadata write failed: {compact_error(str(exc))}")

    errors: list[str] = []
    if metadata.cover_urls and not cover_embedded:
        if cover_error:
            errors.append(f"cover download failed: {cover_error}")
        elif cover:
            errors.append(f"cover format unsupported: {cover.mime_type}")
    return MetadataWriteResult(
        cover_embedded=cover_embedded,
        lyrics_embedded=lyrics_embedded,
        error="; ".join(errors),
    )
