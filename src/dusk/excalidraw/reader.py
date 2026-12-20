"""Read Excalidraw scenes from `.excalidraw.md` (json or compressed-json) and `.excalidraw`."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


_KEY_STR_BASE64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="
_BASE64_REV = {ch: idx for idx, ch in enumerate(_KEY_STR_BASE64)}

_JSON_BLOCK = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
_COMPRESSED_BLOCK = re.compile(r"```compressed-json\s*\n(.*?)\n```", re.DOTALL)


def _lz_decompress(length: int, reset_value: int, get_next_value: Any) -> str:
    dictionary: dict[int, str] = {0: "0", 1: "1", 2: "2"}
    enlarge_in = 4
    dict_size = 4
    num_bits = 3
    result: list[str] = []

    data_val = get_next_value(0)
    data_position = reset_value
    data_index = 1

    def read_bits(n: int) -> int:
        nonlocal data_val, data_position, data_index
        bits = 0
        maxpower = 1 << n
        power = 1
        while power != maxpower:
            resb = data_val & data_position
            data_position >>= 1
            if data_position == 0:
                data_position = reset_value
                data_val = get_next_value(data_index)
                data_index += 1
            bits |= (1 if resb > 0 else 0) * power
            power <<= 1
        return bits

    next_val = read_bits(2)
    if next_val == 0:
        c = chr(read_bits(8))
    elif next_val == 1:
        c = chr(read_bits(16))
    elif next_val == 2:
        return ""
    else:
        return ""

    dictionary[3] = c
    w = c
    result.append(c)

    while True:
        if data_index > length:
            return ""
        cc = read_bits(num_bits)
        if cc == 0:
            dictionary[dict_size] = chr(read_bits(8))
            cc = dict_size
            dict_size += 1
            enlarge_in -= 1
        elif cc == 1:
            dictionary[dict_size] = chr(read_bits(16))
            cc = dict_size
            dict_size += 1
            enlarge_in -= 1
        elif cc == 2:
            return "".join(result)

        if enlarge_in == 0:
            enlarge_in = 1 << num_bits
            num_bits += 1

        if cc in dictionary:
            entry = dictionary[cc]
        elif cc == dict_size:
            entry = w + w[0]
        else:
            return ""

        result.append(entry)
        dictionary[dict_size] = w + entry[0]
        dict_size += 1
        enlarge_in -= 1
        w = entry

        if enlarge_in == 0:
            enlarge_in = 1 << num_bits
            num_bits += 1


def decompress_from_base64(encoded: str) -> str:
    """Decompress an LZString Base64 payload (used by Obsidian Excalidraw `compressed-json`)."""
    cleaned = re.sub(r"\s+", "", encoded)
    if not cleaned:
        return ""
    return _lz_decompress(len(cleaned), 32, lambda i: _BASE64_REV.get(cleaned[i], 0))


def load_excalidraw_scene(path: Path) -> dict[str, Any]:
    """Load an Excalidraw scene dict from `.excalidraw` or `.excalidraw.md`."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".excalidraw" or path.suffix == ".json":
        return json.loads(text)

    match = _JSON_BLOCK.search(text)
    if match:
        return json.loads(match.group(1))

    compressed = _COMPRESSED_BLOCK.search(text)
    if compressed:
        decoded = decompress_from_base64(compressed.group(1))
        if not decoded:
            raise ValueError(f"failed to decompress Excalidraw scene in {path.name}")
        return json.loads(decoded)

    raise ValueError(f"no Excalidraw JSON or compressed-json block found in {path.name}")
