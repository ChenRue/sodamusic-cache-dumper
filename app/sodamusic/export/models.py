"""导出结果数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sodamusic.media.probe import AudioProbeResult
from sodamusic.metadata.tags import MetadataWriteResult


@dataclass
class ExportRecord:
    """写入 manifest 的一行导出结果。"""

    source: Path
    output: Path | None
    track_id: str
    title: str
    artists: str
    album: str
    quality: str
    bitrate: int | None
    duration_ms: int | None
    cache_uuid: str
    resource_id: str
    extension: str
    source_extension: str
    indexed_extension: str
    indexed_codec_type: str
    output_format: str
    output_container: str
    output_codec_type: str
    output_sample_rate: int | None
    output_bits_per_sample: int | None
    output_probe_error: str
    output_matches_request: bool | None
    output_mismatch_reason: str
    source_size: int
    indexed_size: int | None
    encrypted: bool
    encryption_method: str
    index_key_id: str
    mp4_scheme: str
    mp4_key_id: str
    mp4_has_sample_encryption: bool
    decrypted: bool
    copied: bool
    skipped_reason: str
    cover_embedded: bool = False
    lyrics_embedded: bool = False
    metadata_error: str = ""

    def as_dict(self) -> dict[str, Any]:
        """转换成 manifest 使用的扁平字典。"""
        return {
            "source": str(self.source),
            "output": str(self.output) if self.output else "",
            "track_id": self.track_id,
            "title": self.title,
            "artists": self.artists,
            "album": self.album,
            "quality": self.quality,
            "bitrate": self.bitrate,
            "duration_ms": self.duration_ms,
            "cache_uuid": self.cache_uuid,
            "resource_id": self.resource_id,
            "extension": self.extension,
            "source_extension": self.source_extension,
            "indexed_extension": self.indexed_extension,
            "indexed_codec_type": self.indexed_codec_type,
            "output_format": self.output_format,
            "output_container": self.output_container,
            "output_codec_type": self.output_codec_type,
            "output_sample_rate": self.output_sample_rate,
            "output_bits_per_sample": self.output_bits_per_sample,
            "output_probe_error": self.output_probe_error,
            "output_matches_request": self.output_matches_request,
            "output_mismatch_reason": self.output_mismatch_reason,
            "source_size": self.source_size,
            "indexed_size": self.indexed_size,
            "encrypted": self.encrypted,
            "encryption_method": self.encryption_method,
            "index_key_id": self.index_key_id,
            "mp4_scheme": self.mp4_scheme,
            "mp4_key_id": self.mp4_key_id,
            "mp4_has_sample_encryption": self.mp4_has_sample_encryption,
            "decrypted": self.decrypted,
            "copied": self.copied,
            "skipped_reason": self.skipped_reason,
            "cover_embedded": self.cover_embedded,
            "lyrics_embedded": self.lyrics_embedded,
            "metadata_error": self.metadata_error,
        }


@dataclass
class ExportState:
    """单条导出过程中的可变状态。"""

    source: Path
    destination: Path
    working_source: Path
    source_extension: str
    media_encrypted: bool
    source_encrypted: bool
    decrypted: bool
    copied: bool
    skipped_reason: str
    temp_decrypted: Path | None = None
    metadata_result: MetadataWriteResult = field(default_factory=MetadataWriteResult)
    output_probe: AudioProbeResult = field(default_factory=AudioProbeResult)
    output_matches_request: bool | None = None
    output_mismatch_reason: str = ""
