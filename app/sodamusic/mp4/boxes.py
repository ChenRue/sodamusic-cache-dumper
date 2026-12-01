"""MP4 盒子（box）遍历与采样表解析。

只做只读解析，用于 CENC 解密与加密信息诊断。
"""

from __future__ import annotations

import struct


def iter_mp4_boxes(data: bytes, start: int, end: int) -> list[tuple[int, int, str, int]]:
    """遍历 [start, end) 区间内的同级盒子，返回 (偏移, 大小, 类型, 头长度)。"""
    boxes: list[tuple[int, int, str, int]] = []
    offset = start
    while offset + 8 <= end:
        size = struct.unpack(">I", data[offset : offset + 4])[0]
        box_type = data[offset + 4 : offset + 8].decode("latin1", "replace")
        header_size = 8
        if size == 1:
            # size == 1 表示使用 64 位扩展长度
            if offset + 16 > end:
                break
            size = struct.unpack(">Q", data[offset + 8 : offset + 16])[0]
            header_size = 16
        elif size == 0:
            # size == 0 表示一直延伸到容器末尾
            size = end - offset

        if size < header_size or offset + size > end:
            break
        boxes.append((offset, size, box_type, header_size))
        offset += size
    return boxes


def mp4_child_start(
    box_type: str,
    offset: int,
    header_size: int,
) -> int | None:
    """返回子盒子区域的起始偏移；非容器盒子返回 None。"""
    if box_type in {"moov", "trak", "mdia", "minf", "stbl", "sinf", "schi"}:
        return offset + header_size
    if box_type == "stsd":
        # stsd 头部有 version/flags + entry_count 共 8 字节
        return offset + header_size + 8
    if box_type == "meta":
        # meta 是 FullBox，额外 4 字节 version/flags
        return offset + header_size + 4
    if box_type in {"enca", "encv", "mp4a", "fLaC", "avc1", "hvc1"}:
        # 采样描述（sample entry）固定头部为 28 字节
        return offset + header_size + 28
    return None


def first_mp4_box(
    boxes: dict[str, list[tuple[int, int, int]]],
    box_type: str,
) -> tuple[int, int, int]:
    """取指定类型的第一个盒子，缺失时报错。"""
    values = boxes.get(box_type) or []
    if not values:
        raise ValueError(f"MP4 box not found: {box_type}")
    return values[0]


def collect_mp4_boxes(data: bytes | bytearray) -> dict[str, list[tuple[int, int, int]]]:
    """递归收集全部盒子，按类型分组。"""
    boxes: dict[str, list[tuple[int, int, int]]] = {}

    def walk(start: int, end: int) -> None:
        for offset, size, box_type, header_size in iter_mp4_boxes(data, start, end):
            boxes.setdefault(box_type, []).append((offset, size, header_size))
            child_start = mp4_child_start(box_type, offset, header_size)
            if child_start is not None and child_start < offset + size:
                walk(child_start, offset + size)

    walk(0, len(data))
    return boxes


def parse_stsz(data: bytes | bytearray, box: tuple[int, int, int]) -> list[int]:
    """解析采样大小表（stsz），恒定大小时展开为列表。"""
    offset, _size, header_size = box
    payload = offset + header_size
    sample_size = struct.unpack(">I", data[payload + 4 : payload + 8])[0]
    sample_count = struct.unpack(">I", data[payload + 8 : payload + 12])[0]
    if sample_size:
        return [sample_size] * sample_count
    table_start = payload + 12
    return [
        struct.unpack(">I", data[table_start + index * 4 : table_start + index * 4 + 4])[0]
        for index in range(sample_count)
    ]


def parse_stco(data: bytes | bytearray, box: tuple[int, int, int]) -> list[int]:
    """解析 32 位块偏移表（stco）。"""
    offset, _size, header_size = box
    payload = offset + header_size
    entry_count = struct.unpack(">I", data[payload + 4 : payload + 8])[0]
    table_start = payload + 8
    return [
        struct.unpack(">I", data[table_start + index * 4 : table_start + index * 4 + 4])[0]
        for index in range(entry_count)
    ]


def parse_co64(data: bytes | bytearray, box: tuple[int, int, int]) -> list[int]:
    """解析 64 位块偏移表（co64）。"""
    offset, _size, header_size = box
    payload = offset + header_size
    entry_count = struct.unpack(">I", data[payload + 4 : payload + 8])[0]
    table_start = payload + 8
    return [
        struct.unpack(">Q", data[table_start + index * 8 : table_start + index * 8 + 8])[0]
        for index in range(entry_count)
    ]


def parse_stsc(data: bytes | bytearray, box: tuple[int, int, int]) -> list[tuple[int, int, int]]:
    """解析采样到块映射表（stsc），元素为 (first_chunk, samples_per_chunk, sample_desc_index)。"""
    offset, _size, header_size = box
    payload = offset + header_size
    entry_count = struct.unpack(">I", data[payload + 4 : payload + 8])[0]
    table_start = payload + 8
    return [
        struct.unpack(">III", data[table_start + index * 12 : table_start + index * 12 + 12])
        for index in range(entry_count)
    ]


def sample_offsets(
    sample_sizes: list[int],
    chunk_offsets: list[int],
    sample_to_chunk: list[tuple[int, int, int]],
) -> list[int]:
    """把「块偏移 + 每块采样数 + 采样大小」换算成每个采样的绝对文件偏移。"""
    offsets: list[int] = []
    sample_index = 0
    chunk_count = len(chunk_offsets)

    # 预处理：把 stsc 展开成 块号 -> 生效条目 的查表结构
    # stsc 条目的 first_chunk 单调递增
    entry_for_chunk: dict[int, tuple[int, int, int]] = {}
    for i, entry in enumerate(sample_to_chunk):
        first_chunk = entry[0]
        end_chunk = sample_to_chunk[i + 1][0] if i + 1 < len(sample_to_chunk) else chunk_count + 1
        for c in range(first_chunk, end_chunk):
            entry_for_chunk[c] = entry

    for chunk_index, chunk_offset in enumerate(chunk_offsets, start=1):
        active_entry = entry_for_chunk.get(chunk_index)
        if active_entry is None:
            raise ValueError(f"no stsc entry for chunk {chunk_index}")

        position = chunk_offset
        samples_expected = active_entry[1]
        samples_added = 0
        for _ in range(samples_expected):
            if sample_index >= len(sample_sizes):
                break
            offsets.append(position)
            position += sample_sizes[sample_index]
            sample_index += 1
            samples_added += 1
        if samples_added != samples_expected:
            raise ValueError(
                f"stsc says {samples_expected} samples in chunk {chunk_index} "
                f"but only {samples_added} left"
            )

    if len(offsets) != len(sample_sizes):
        raise ValueError(f"sample offset count mismatch: {len(offsets)} != {len(sample_sizes)}")
    return offsets


def parse_senc(data: bytes | bytearray, box: tuple[int, int, int]) -> list[tuple[bytes, list[tuple[int, int]]]]:
    """解析采样加密信息表（senc），返回每个采样的 (IV, 子采样表)。"""
    offset, size, header_size = box
    payload = offset + header_size
    payload_end = offset + size
    flags = int.from_bytes(data[payload : payload + 4], "big") & 0xFFFFFF
    sample_count = struct.unpack(">I", data[payload + 4 : payload + 8])[0]
    position = payload + 8
    samples: list[tuple[bytes, list[tuple[int, int]]]] = []

    for _ in range(sample_count):
        if position + 8 > payload_end:
            raise ValueError("truncated senc IV table")
        iv = bytes(data[position : position + 8])
        position += 8
        subsamples: list[tuple[int, int]] = []
        if flags & 0x02:
            # 0x02 表示存在子采样表
            if position + 2 > payload_end:
                raise ValueError("truncated senc subsample count")
            subsample_count = struct.unpack(">H", data[position : position + 2])[0]
            position += 2
            for _ in range(subsample_count):
                if position + 6 > payload_end:
                    raise ValueError("truncated senc subsample table")
                clear_size = struct.unpack(">H", data[position : position + 2])[0]
                encrypted_size = struct.unpack(">I", data[position + 2 : position + 6])[0]
                position += 6
                subsamples.append((clear_size, encrypted_size))
        samples.append((iv, subsamples))

    return samples


def encrypted_sample_entry_original_formats(data: bytes | bytearray) -> list[tuple[int, bytes]]:
    """收集加密采样描述里的原始格式（frma），用于解密后还原 box 类型。"""
    values: list[tuple[int, bytes]] = []

    def walk(start: int, end: int, encrypted_entry_offset: int | None = None) -> None:
        for offset, size, box_type, header_size in iter_mp4_boxes(data, start, end):
            payload_start = offset + header_size
            payload_end = offset + size
            next_encrypted_entry_offset = encrypted_entry_offset
            if box_type in {"enca", "encv"}:
                next_encrypted_entry_offset = offset
            elif box_type == "frma" and encrypted_entry_offset is not None and payload_start + 4 <= payload_end:
                values.append((encrypted_entry_offset, bytes(data[payload_start : payload_start + 4])))

            child_start = mp4_child_start(box_type, offset, header_size)
            if child_start is not None and child_start < payload_end:
                walk(child_start, payload_end, next_encrypted_entry_offset)

    walk(0, len(data))
    return values
