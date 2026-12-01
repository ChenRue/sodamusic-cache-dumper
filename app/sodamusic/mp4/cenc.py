"""离线 CENC（AES-CTR）解密。

原理：读取 stsz/stsc/stco(co64)/senc 得到每个采样偏移与 IV，
再用 AES-CTR 逐采样解密，最后把加密采样描述 enca 还原为原始格式。
"""

from __future__ import annotations

from pathlib import Path

from sodamusic.mp4.boxes import (
    collect_mp4_boxes,
    encrypted_sample_entry_original_formats,
    first_mp4_box,
    parse_co64,
    parse_senc,
    parse_stco,
    parse_stsc,
    parse_stsz,
    sample_offsets,
)


def decrypt_cenc_mp4(source: Path, destination: Path, key_hex: str) -> None:
    """把加密缓存解密到 destination（写入时使用临时文件 + 原子替换）。"""
    try:
        from Crypto.Cipher import AES
    except ImportError as exc:
        raise RuntimeError("pycryptodome is required for offline CENC decryption") from exc

    key = bytes.fromhex(key_hex)
    if len(key) != 16:
        raise RuntimeError(f"decoded CENC key must be 16 bytes, got {len(key)}")

    data = bytearray(source.read_bytes())
    boxes = collect_mp4_boxes(data)
    sample_sizes = parse_stsz(data, first_mp4_box(boxes, "stsz"))
    # 大文件可能使用 64 位块偏移表 co64
    chunk_offsets = (
        parse_stco(data, first_mp4_box(boxes, "stco"))
        if boxes.get("stco")
        else parse_co64(data, first_mp4_box(boxes, "co64"))
    )
    offsets = sample_offsets(sample_sizes, chunk_offsets, parse_stsc(data, first_mp4_box(boxes, "stsc")))
    encryption_samples = parse_senc(data, first_mp4_box(boxes, "senc"))
    if len(encryption_samples) != len(sample_sizes):
        raise RuntimeError(
            f"senc sample count mismatch: {len(encryption_samples)} != {len(sample_sizes)}"
        )

    for offset, size, (iv, subsamples) in zip(offsets, sample_sizes, encryption_samples):
        # CENC 规范：IV 作为 AES-CTR nonce，计数器从 0 开始
        cipher = AES.new(key, AES.MODE_CTR, nonce=iv, initial_value=0)
        if subsamples:
            # 子采样模式：跳过明文区，只解密加密区
            position = offset
            for clear_size, encrypted_size in subsamples:
                position += clear_size
                encrypted = bytes(data[position : position + encrypted_size])
                data[position : position + encrypted_size] = cipher.decrypt(encrypted)
                position += encrypted_size
        else:
            encrypted = bytes(data[offset : offset + size])
            data[offset : offset + size] = cipher.decrypt(encrypted)

    # 还原采样描述类型（enca -> 原始格式），让播放器能正常识别
    original_formats = dict(encrypted_sample_entry_original_formats(data))
    for offset, _size, _header_size in boxes.get("enca", []):
        data[offset + 4 : offset + 8] = original_formats.get(offset, b"mp4a")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_output = destination.parent / f".{destination.stem}.tmp{destination.suffix}"
    temp_output.write_bytes(data)
    temp_output.replace(destination)
