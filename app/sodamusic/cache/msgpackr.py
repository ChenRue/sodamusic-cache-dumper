"""最小 MessagePack 读取器，支持 SodaMusic 使用的 msgpackr 记录扩展。

msgpackr 会在数据流中先写入「记录定义」（ext type 0x72 + 记录 id + 字段名数组），
后续同结构的对象只用 0x40~0x7F 的正定长整数引用该记录 id，字段值按顺序内联。
"""

from __future__ import annotations

import mmap
import struct
from typing import Any


class MsgpackrReader:
    """带 msgpackr 记录扩展支持的流式 MessagePack 读取器。"""

    def __init__(self, data: bytes | mmap.mmap, pos: int = 0):
        self.data = data
        # pos 允许直接在 mmap 上定位读取，避免为每条记录复制剩余全部字节
        self.pos = pos
        # 记录 id -> 字段名列表
        self.records: dict[int, list[str]] = {}

    def read(self, length: int) -> bytes:
        """读取固定长度字节并推进游标。"""
        if self.pos + length > len(self.data):
            raise EOFError(f"unexpected end of data at {self.pos}")
        value = self.data[self.pos : self.pos + length]
        self.pos += length
        return value

    def unpack(self) -> Any:
        """读取一个完整的 MessagePack 值。"""
        start = self.pos
        code = self.read(1)[0]

        # msgpackr 记录引用：前面已定义过该记录 id 时，按字段名依次读取值
        if 0x40 <= code <= 0x7F and code in self.records:
            return {key: self.unpack() for key in self.records[code]}

        if code <= 0x7F:
            return code
        if code >= 0xE0:
            return code - 256
        if 0xA0 <= code <= 0xBF:
            return self.read(code & 0x1F).decode("utf-8", "replace")
        if 0x90 <= code <= 0x9F:
            return [self.unpack() for _ in range(code & 0x0F)]
        if 0x80 <= code <= 0x8F:
            return {self.unpack(): self.unpack() for _ in range(code & 0x0F)}

        if code == 0xC0:
            return None
        if code == 0xC1:
            return None
        if code == 0xC2:
            return False
        if code == 0xC3:
            return True
        if code == 0xC4:
            return self.read(self.read(1)[0])
        if code == 0xC5:
            return self.read(struct.unpack(">H", self.read(2))[0])
        if code == 0xC6:
            return self.read(struct.unpack(">I", self.read(4))[0])
        # ext8/16/32：记录定义本身不产生值，返回 None 时继续读下一个值
        if code == 0xC7:
            result = self.unpack_ext(self.read(1)[0])
            if result is None:
                return self.unpack()
            return result
        if code == 0xC8:
            result = self.unpack_ext(struct.unpack(">H", self.read(2))[0])
            if result is None:
                return self.unpack()
            return result
        if code == 0xC9:
            result = self.unpack_ext(struct.unpack(">I", self.read(4))[0])
            if result is None:
                return self.unpack()
            return result
        if code == 0xCA:
            return struct.unpack(">f", self.read(4))[0]
        if code == 0xCB:
            return struct.unpack(">d", self.read(8))[0]
        if code == 0xCC:
            return self.read(1)[0]
        if code == 0xCD:
            return struct.unpack(">H", self.read(2))[0]
        if code == 0xCE:
            return struct.unpack(">I", self.read(4))[0]
        if code == 0xCF:
            return struct.unpack(">Q", self.read(8))[0]
        if code == 0xD0:
            return struct.unpack(">b", self.read(1))[0]
        if code == 0xD1:
            return struct.unpack(">h", self.read(2))[0]
        if code == 0xD2:
            return struct.unpack(">i", self.read(4))[0]
        if code == 0xD3:
            return struct.unpack(">q", self.read(8))[0]
        if code in (0xD4, 0xD5, 0xD6, 0xD7, 0xD8):
            lengths = {0xD4: 1, 0xD5: 2, 0xD6: 4, 0xD7: 8, 0xD8: 16}
            result = self.unpack_ext(lengths[code])
            if result is None:
                return self.unpack()
            return result
        if code == 0xD9:
            return self.read(self.read(1)[0]).decode("utf-8", "replace")
        if code == 0xDA:
            return self.read(struct.unpack(">H", self.read(2))[0]).decode(
                "utf-8", "replace"
            )
        if code == 0xDB:
            return self.read(struct.unpack(">I", self.read(4))[0]).decode(
                "utf-8", "replace"
            )
        if code == 0xDC:
            return [self.unpack() for _ in range(struct.unpack(">H", self.read(2))[0])]
        if code == 0xDD:
            return [self.unpack() for _ in range(struct.unpack(">I", self.read(4))[0])]
        if code == 0xDE:
            return {
                self.unpack(): self.unpack()
                for _ in range(struct.unpack(">H", self.read(2))[0])
            }
        if code == 0xDF:
            return {
                self.unpack(): self.unpack()
                for _ in range(struct.unpack(">I", self.read(4))[0])
            }

        raise ValueError(f"unsupported msgpack code {code:#x} at offset {start}")

    def unpack_ext(self, payload_length: int) -> Any:
        """读取扩展类型；遇到 0x72 记录定义则登记字段名并返回 None。"""
        ext_type = self.read(1)[0]
        payload = self.read(payload_length)

        if ext_type == 0x72:
            record_id = payload[0]
            keys = self.unpack()
            if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                raise ValueError(f"invalid msgpackr record definition {record_id}")
            self.records[record_id] = keys
            # 连续出现的记录定义需要一次性全部登记：
            # 若后续字节仍是 0x72 定义则继续消费，否则回退让 unpack() 处理。
            while self.pos < len(self.data):
                next_byte = self.data[self.pos]
                # 记录引用：交给 unpack() 处理
                if 0x40 <= next_byte <= 0x7F:
                    return None
                # 定长 ext 标记（0xD4..0xD8）
                if next_byte in (0xD4, 0xD5, 0xD6, 0xD7, 0xD8):
                    lengths = {0xD4: 1, 0xD5: 2, 0xD6: 4, 0xD7: 8, 0xD8: 16}
                    if self.pos + 1 >= len(self.data) or self.data[self.pos + 1] != 0x72:
                        break
                    payload_len = lengths[next_byte]
                    self.pos += 2  # 跳过标记与 ext 类型
                    nested_payload = self.read(payload_len)
                    nested_record_id = nested_payload[0]
                    nested_keys = self.unpack()
                    if not isinstance(nested_keys, list) or not all(
                        isinstance(key, str) for key in nested_keys
                    ):
                        raise ValueError(
                            f"invalid msgpackr record definition {nested_record_id}"
                        )
                    self.records[nested_record_id] = nested_keys
                    continue
                # 变长 ext 标记（0xC7..0xC9）
                if next_byte in (0xC7, 0xC8, 0xC9):
                    saved_pos = self.pos
                    try:
                        ext_code = self.data[self.pos]
                        peek = self.pos + 1
                        if ext_code == 0xC7:
                            ext_len = self.data[peek]
                            peek += 1
                        elif ext_code == 0xC8:
                            ext_len = struct.unpack(">H", self.data[peek : peek + 2])[0]
                            peek += 2
                        else:  # 0xC9
                            ext_len = struct.unpack(">I", self.data[peek : peek + 4])[0]
                            peek += 4
                        # 后面不是 0x72 定义就回退，交由上层按普通值读取
                        if peek >= len(self.data) or self.data[peek] != 0x72:
                            self.pos = saved_pos
                            break
                        # 完整消费这一条嵌套记录定义
                        self.pos = peek + 1
                        nested_payload = self.read(ext_len)
                        nested_record_id = nested_payload[0]
                        nested_keys = self.unpack()
                        if not isinstance(nested_keys, list) or not all(
                            isinstance(key, str) for key in nested_keys
                        ):
                            raise ValueError(
                                f"invalid msgpackr record definition {nested_record_id}"
                            )
                        self.records[nested_record_id] = nested_keys
                        continue
                    except (IndexError, struct.error):
                        self.pos = saved_pos
                        break
                # 既不是引用也不是新定义，让上层继续读内联值
                break
            return {key: self.unpack() for key in keys}

        # 其他扩展类型：保留原始十六进制数据，便于诊断
        return {"__ext_type": ext_type, "__ext_data": payload.hex()}
