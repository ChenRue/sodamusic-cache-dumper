"""单条 / 批量导出流水线。

流程：定位缓存文件 → 必要时离线解密 → 复制或转码 → 校验输出 → 写入元数据。
任何一步失败都记录到 skipped_reason，不影响整批导出。
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

from sodamusic.cache.records import (
    compact_names,
    find_track,
    is_encrypted,
    record_cache_uuid,
    record_indexed_size,
    record_spade,
    selected_video_item,
)
from sodamusic.cache.sources import best_source_candidate, build_size_index
from sodamusic.export.models import ExportRecord, ExportState
from sodamusic.media.probe import output_match_result, probe_audio_output
from sodamusic.media.sniff import export_extension, sniff_extension
from sodamusic.media.transcode import (
    can_decode_audio,
    transcode_to_flac,
    transcode_to_mp3,
)
from sodamusic.metadata.tags import audio_metadata_from_record, write_audio_metadata
from sodamusic.mp4.cenc import decrypt_cenc_mp4
from sodamusic.mp4.summary import mp4_encryption_summary
from sodamusic.spade import decode_spade
from sodamusic.utils import (
    compact_error,
    reserve_unique_path,
    resolve_tool,
    safe_filename,
)


def _resolve_source_state(
    state: ExportState,
    record: dict[str, Any],
    *,
    dry_run: bool,
    output_format: str,
    device_node: Path | None,
    fixed_key_hex: str | None,
    decoded_spades: dict[str, str],
) -> None:
    """按需对 CENC 加密缓存做离线解密，并更新 state。"""
    source_size = state.source.stat().st_size if state.source.exists() else 0

    if state.media_encrypted and state.source_extension in {"m4a", "mp4"} and output_format != "original":
        spade = record_spade(record, source_size=source_size or None)
        if not fixed_key_hex and not spade:
            state.skipped_reason = "encrypted media is missing spade key material"
        elif not fixed_key_hex and not device_node:
            state.skipped_reason = "SodaMusic device.node not found; cannot decode spade key"
        elif not fixed_key_hex and not resolve_tool("node"):
            state.skipped_reason = "node executable not found; cannot load SodaMusic device.node"
        else:
            try:
                key_hex = fixed_key_hex or decoded_spades.get(spade) or decode_spade(spade, device_node)
                if output_format == "playable" and state.source_extension == "m4a" and not dry_run:
                    # playable + m4a 可以直接解密到最终目标文件，省一次复制
                    decrypt_cenc_mp4(state.source, state.destination, key_hex)
                    state.working_source = state.destination
                    state.copied = True
                else:
                    # 其他格式先解密到临时文件，后续再转码
                    with tempfile.NamedTemporaryFile(
                        prefix="soda-decrypted-", suffix=f".{state.source_extension}", delete=False
                    ) as fh:
                        state.temp_decrypted = Path(fh.name)
                    state.temp_decrypted.unlink(missing_ok=True)
                    decrypt_cenc_mp4(state.source, state.temp_decrypted, key_hex)
                    state.working_source = state.temp_decrypted
                state.media_encrypted = False
                state.decrypted = True
            except Exception as exc:
                if state.temp_decrypted:
                    state.temp_decrypted.unlink(missing_ok=True)
                state.skipped_reason = f"offline decrypt failed: {compact_error(str(exc))}"


def _transcode_or_copy(
    state: ExportState,
    *,
    dry_run: bool,
    output_format: str,
    mp3_bitrate_kbps: int,
    mp3_transcoder: str | None,
    verify_audio: bool,
    output_dir: Path,
) -> None:
    """按目标格式复制或转码；结束时清理临时解密文件。"""
    try:
        if state.skipped_reason:
            pass
        elif output_format == "playable":
            if dry_run:
                state.skipped_reason = "dry run"
            elif state.copied:
                # 已直接解密到目标文件时，仅按需做解码验证
                if state.decrypted or verify_audio:
                    decodable, decode_error = can_decode_audio(state.working_source, state.source_extension)
                    if not decodable:
                        state.working_source.unlink(missing_ok=True)
                        state.copied = False
                        state.skipped_reason = f"audio decode failed: {decode_error}"
            else:
                decodable, decode_error = can_decode_audio(state.working_source, state.source_extension)
                if not decodable:
                    if state.media_encrypted:
                        state.skipped_reason = (
                            "encrypted media cannot be decoded to playable audio"
                            + (f": {decode_error}" if decode_error else "")
                        )
                    else:
                        state.skipped_reason = f"audio decode failed: {decode_error}"
                else:
                    output_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(state.working_source, state.destination)
                    state.copied = True
        elif output_format == "mp3":
            if state.source_extension == "mp3":
                if dry_run:
                    state.skipped_reason = "dry run"
                else:
                    output_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(state.working_source, state.destination)
                    state.copied = True
            elif state.media_encrypted:
                decodable, decode_error = can_decode_audio(state.working_source, state.source_extension)
                if decodable and dry_run:
                    state.skipped_reason = "dry run"
                elif decodable and mp3_transcoder:
                    try:
                        transcode_to_mp3(
                            state.working_source,
                            state.destination,
                            bitrate_kbps=mp3_bitrate_kbps,
                            transcoder=mp3_transcoder,
                        )
                    except RuntimeError as exc:
                        state.skipped_reason = f"mp3 transcode failed: {exc}"
                    else:
                        state.copied = True
                elif decodable:
                    state.skipped_reason = "mp3 transcoder not found; install ffmpeg"
                else:
                    state.skipped_reason = (
                        "encrypted media cannot be decoded to playable audio"
                        + (f": {decode_error}" if decode_error else "")
                    )
            elif not mp3_transcoder:
                state.skipped_reason = "mp3 transcoder not found; install ffmpeg"
            elif dry_run:
                state.skipped_reason = "dry run"
            else:
                try:
                    transcode_to_mp3(
                        state.working_source,
                        state.destination,
                        bitrate_kbps=mp3_bitrate_kbps,
                        transcoder=mp3_transcoder,
                    )
                except RuntimeError as exc:
                    state.skipped_reason = f"mp3 transcode failed: {exc}"
                else:
                    state.copied = True
        elif output_format == "flac":
            if state.source_extension == "flac":
                if dry_run:
                    state.skipped_reason = "dry run"
                else:
                    output_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(state.working_source, state.destination)
                    state.copied = True
            elif state.media_encrypted:
                decodable, decode_error = can_decode_audio(state.working_source, state.source_extension)
                if decodable and dry_run:
                    state.skipped_reason = "dry run"
                elif decodable and mp3_transcoder:
                    try:
                        transcode_to_flac(
                            state.working_source,
                            state.destination,
                            transcoder=mp3_transcoder,
                        )
                    except RuntimeError as exc:
                        state.skipped_reason = f"flac transcode failed: {exc}"
                    else:
                        state.copied = True
                elif decodable:
                    state.skipped_reason = "flac transcoder not found; install ffmpeg"
                else:
                    state.skipped_reason = (
                        "encrypted media cannot be decoded to playable audio"
                        + (f": {decode_error}" if decode_error else "")
                    )
            elif not mp3_transcoder:
                state.skipped_reason = "flac transcoder not found; install ffmpeg"
            elif dry_run:
                state.skipped_reason = "dry run"
            else:
                try:
                    transcode_to_flac(
                        state.working_source,
                        state.destination,
                        transcoder=mp3_transcoder,
                    )
                except RuntimeError as exc:
                    state.skipped_reason = f"flac transcode failed: {exc}"
                else:
                    state.copied = True
        else:
            # original：原样复制缓存文件
            if dry_run:
                state.skipped_reason = "dry run"
            else:
                output_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(state.source, state.destination)
                state.copied = True
    finally:
        if state.temp_decrypted:
            state.temp_decrypted.unlink(missing_ok=True)


def _finalize_output(
    state: ExportState,
    record: dict[str, Any],
    *,
    dry_run: bool,
    output_format: str,
    require_output_match: bool,
    title: str,
    artists: str,
    album: str,
) -> None:
    """探测导出结果并在需要时校验格式，最后写入元数据。"""
    if state.copied and not dry_run and output_format != "original":
        state.output_probe = probe_audio_output(state.destination)
        state.output_matches_request, state.output_mismatch_reason = output_match_result(
            output_format=output_format,
            extension=state.destination.suffix.lstrip("."),
            probe=state.output_probe,
        )
        if require_output_match and state.output_matches_request is False:
            # 严格模式下直接删掉不匹配的输出，避免用户拿到错误文件
            state.destination.unlink(missing_ok=True)
            state.copied = False
            state.skipped_reason = f"output mismatch: {state.output_mismatch_reason}"
        else:
            state.metadata_result = write_audio_metadata(
                state.destination,
                state.destination.suffix.lstrip("."),
                audio_metadata_from_record(
                    record,
                    title=title,
                    artists=artists,
                    album=album,
                ),
            )


def build_export_record(
    record: dict[str, Any],
    cache_dir: Path,
    output_dir: Path,
    *,
    dry_run: bool,
    overwrite: bool,
    output_format: str,
    mp3_bitrate_kbps: int,
    mp3_transcoder: str | None,
    device_node: Path | None,
    fixed_key_hex: str | None,
    decoded_spades: dict[str, str],
    verify_audio: bool,
    allow_size_mismatch: bool,
    reserved_outputs: set[Path],
    size_index: dict[int, list[str]],
    require_output_match: bool = False,
    selected_cache_uuid: str | None = None,
) -> ExportRecord:
    """导出一条记录，返回可写入 manifest 的结果。"""
    info = record.get("info") or {}
    track = find_track(record) or {}

    cache_uuid = selected_cache_uuid or record_cache_uuid(record)
    source = cache_dir / f"{cache_uuid}.bin"
    if not source.exists():
        # chunkId 不可用（或不是文件名）时，按索引声明的大小反查本地 .bin
        fallback = best_source_candidate(record, cache_dir, size_index)
        if fallback:
            cache_uuid = fallback.cache_uuid
            source = cache_dir / f"{cache_uuid}.bin"
    source_size = source.stat().st_size if source.exists() else 0
    video_item = selected_video_item(record, source_size=source_size or None)
    video_meta = video_item.get("video_meta") or {}
    encrypt_info = video_item.get("encrypt_info") or {}
    title = str(track.get("name") or f"track-{info.get('trackId') or cache_uuid}")
    artists = compact_names(track.get("artists") or []) or "Unknown Artist"
    album_obj = track.get("album") if isinstance(track.get("album"), dict) else {}
    album = str(album_obj.get("name") or "")
    quality = str(info.get("quality") or video_meta.get("quality") or "")
    bitrate = info.get("bitrate") or video_meta.get("bitrate")
    duration_ms = track.get("duration")
    indexed_size = record_indexed_size(record, video_meta)
    indexed_codec_type = str(video_meta.get("codec_type") or "")
    indexed_extension = "mp4" if indexed_codec_type == "flac" else str(video_meta.get("vtype") or "")

    if not source.exists():
        # 索引里有记录、磁盘上没有文件
        return ExportRecord(
            source=source,
            output=None,
            track_id=str(info.get("trackId") or track.get("id") or ""),
            title=title,
            artists=artists,
            album=album,
            quality=quality,
            bitrate=bitrate if isinstance(bitrate, int) else None,
            duration_ms=duration_ms if isinstance(duration_ms, int) else None,
            cache_uuid=cache_uuid,
            resource_id=str(record.get("resourceId") or ""),
            extension=export_extension("", output_format) if output_format in {"mp3", "flac"} else "",
            source_extension="",
            indexed_extension=indexed_extension,
            indexed_codec_type=indexed_codec_type,
            output_format=output_format,
            output_container="",
            output_codec_type="",
            output_sample_rate=None,
            output_bits_per_sample=None,
            output_probe_error="",
            output_matches_request=None,
            output_mismatch_reason="",
            source_size=0,
            indexed_size=indexed_size,
            encrypted=is_encrypted(record),
            encryption_method=str(encrypt_info.get("encryption_method") or ""),
            index_key_id=str(encrypt_info.get("kid") or ""),
            mp4_scheme="",
            mp4_key_id="",
            mp4_has_sample_encryption=False,
            decrypted=False,
            copied=False,
            skipped_reason="cache file missing",
        )

    source_extension = sniff_extension(source, video_meta.get("vtype"), video_meta.get("codec_type"))
    media_encrypted = is_encrypted(record, source_size=source_size or None)
    mp4_encryption = {
        "scheme": "",
        "key_id": "",
        "has_sample_encryption": False,
    }
    if source_extension in {"m4a", "mp4"}:
        # 索引没标记加密、但 MP4 采样描述是 enca 时也按加密处理
        # （直接复用上面的盒子解析结果，避免把同一个文件再读一遍）
        mp4_encryption = mp4_encryption_summary(source)
        media_encrypted = media_encrypted or bool(mp4_encryption.get("sample_entry"))
    source_encrypted = media_encrypted

    extension = export_extension(source_extension, output_format)
    quality_suffix = f" [{quality}]" if quality else ""
    base_name = safe_filename(f"{artists} - {title}{quality_suffix}")
    destination = output_dir / f"{base_name}.{extension}"
    if overwrite:
        reserved_outputs.add(destination)
    else:
        destination = reserve_unique_path(destination, reserved_outputs)

    state = ExportState(
        source=source,
        destination=destination,
        working_source=source,
        source_extension=source_extension,
        media_encrypted=media_encrypted,
        source_encrypted=source_encrypted,
        decrypted=False,
        copied=False,
        skipped_reason="",
    )

    if (
        not allow_size_mismatch
        and isinstance(indexed_size, int)
        and source_size != indexed_size
    ):
        state.skipped_reason = f"cache size mismatch: source {source_size} != indexed {indexed_size}"

    _resolve_source_state(
        state,
        record,
        dry_run=dry_run,
        output_format=output_format,
        device_node=device_node,
        fixed_key_hex=fixed_key_hex,
        decoded_spades=decoded_spades,
    )

    _transcode_or_copy(
        state,
        dry_run=dry_run,
        output_format=output_format,
        mp3_bitrate_kbps=mp3_bitrate_kbps,
        mp3_transcoder=mp3_transcoder,
        verify_audio=verify_audio,
        output_dir=output_dir,
    )

    _finalize_output(
        state,
        record,
        dry_run=dry_run,
        output_format=output_format,
        require_output_match=require_output_match,
        title=title,
        artists=artists,
        album=album,
    )

    return ExportRecord(
        source=source,
        output=destination if state.copied or state.skipped_reason == "dry run" else None,
        track_id=str(info.get("trackId") or track.get("id") or ""),
        title=title,
        artists=artists,
        album=album,
        quality=quality,
        bitrate=bitrate if isinstance(bitrate, int) else None,
        duration_ms=duration_ms if isinstance(duration_ms, int) else None,
        cache_uuid=cache_uuid,
        resource_id=str(record.get("resourceId") or ""),
        extension=extension,
        source_extension=source_extension,
        indexed_extension=indexed_extension,
        indexed_codec_type=indexed_codec_type,
        output_format=output_format,
        output_container=state.output_probe.container,
        output_codec_type=state.output_probe.codec_type,
        output_sample_rate=state.output_probe.sample_rate,
        output_bits_per_sample=state.output_probe.bits_per_sample,
        output_probe_error=state.output_probe.error,
        output_matches_request=state.output_matches_request,
        output_mismatch_reason=state.output_mismatch_reason,
        source_size=source_size,
        indexed_size=indexed_size,
        encrypted=source_encrypted,
        encryption_method=str(encrypt_info.get("encryption_method") or ""),
        index_key_id=str(encrypt_info.get("kid") or ""),
        mp4_scheme=str(mp4_encryption.get("scheme") or ""),
        mp4_key_id=str(mp4_encryption.get("key_id") or ""),
        mp4_has_sample_encryption=bool(mp4_encryption.get("has_sample_encryption")),
        decrypted=state.decrypted,
        copied=state.copied,
        skipped_reason=state.skipped_reason,
        cover_embedded=state.metadata_result.cover_embedded,
        lyrics_embedded=state.metadata_result.lyrics_embedded,
        metadata_error=state.metadata_result.error,
    )


def export_records(
    selected: list[tuple[dict[str, Any], str]],
    cache_dir: Path,
    output_dir: Path,
    *,
    dry_run: bool,
    overwrite: bool,
    default_format: str,
    mp3_bitrate_kbps: int,
    mp3_transcoder: str | None,
    device_node: Path | None,
    fixed_key_hex: str | None,
    decoded_spades: dict[str, str],
    verify_audio: bool,
    allow_size_mismatch: bool,
    require_output_match: bool,
    progress: bool,
) -> list[ExportRecord]:
    """逐条导出并打印进度行（Web 端依赖这些进度行解析任务进度）。"""
    reserved_outputs: set[Path] = set()
    size_index = build_size_index(cache_dir)
    rows: list[ExportRecord] = []
    for index, (record, selected_format, selected_cache_uuid) in enumerate(selected, start=1):
        output_format = selected_format or default_format
        row = build_export_record(
            record,
            cache_dir,
            output_dir,
            dry_run=dry_run,
            overwrite=overwrite,
            output_format=output_format,
            mp3_bitrate_kbps=mp3_bitrate_kbps,
            mp3_transcoder=mp3_transcoder if output_format in {"mp3", "flac"} else None,
            device_node=device_node,
            fixed_key_hex=fixed_key_hex,
            decoded_spades=decoded_spades,
            verify_audio=verify_audio,
            allow_size_mismatch=allow_size_mismatch,
            reserved_outputs=reserved_outputs,
            size_index=size_index,
            require_output_match=require_output_match,
            selected_cache_uuid=selected_cache_uuid,
        )
        rows.append(row)
        if progress:
            if row.copied:
                state = "exported"
            elif row.skipped_reason == "dry run":
                state = "dry-run"
            elif row.skipped_reason:
                state = "skipped"
            else:
                state = "processed"
            name = compact_error(f"{row.artists} - {row.title}", limit=120)
            print(f"Progress: {index}/{len(selected)} {state}: {name}", flush=True)
    return rows
