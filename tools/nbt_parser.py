#!/usr/bin/env python3
"""Zero-dependency pure-Python Minecraft NBT parser for Hypixel SkyBlock inventory blobs."""

import base64
import gzip
import io
import re
import struct
from typing import Any

MC_COLOR_RE = re.compile(r"§[0-9a-fk-orA-FK-OR]")


def strip_mc(text: Any) -> str:
    return MC_COLOR_RE.sub("", str(text or "")).strip()


class _Reader:
    __slots__ = ("buf", "pos", "length")

    def __init__(self, data: bytes):
        self.buf = data
        self.pos = 0
        self.length = len(data)

    def read(self, n: int) -> bytes:
        end = self.pos + n
        if end > self.length:
            raise EOFError(f"Unexpected EOF in NBT stream at {self.pos}/{self.length}")
        chunk = self.buf[self.pos : end]
        self.pos = end
        return chunk

    def read_fmt(self, fmt: str):
        size = struct.calcsize(fmt)
        return struct.unpack(fmt, self.read(size))

    def read_string(self) -> str:
        (slen,) = self.read_fmt(">H")
        return self.read(slen).decode("utf-8", errors="replace")

    def read_payload(self, tag_type: int) -> Any:
        if tag_type == 1:  # Byte
            return self.read_fmt(">b")[0]
        if tag_type == 2:  # Short
            return self.read_fmt(">h")[0]
        if tag_type == 3:  # Int
            return self.read_fmt(">i")[0]
        if tag_type == 4:  # Long
            return self.read_fmt(">q")[0]
        if tag_type == 5:  # Float
            return self.read_fmt(">f")[0]
        if tag_type == 6:  # Double
            return self.read_fmt(">d")[0]
        if tag_type == 7:  # Byte_Array
            (n,) = self.read_fmt(">i")
            return list(self.read(n))
        if tag_type == 8:  # String
            return self.read_string()
        if tag_type == 9:  # List
            (elem_type,) = self.read_fmt(">b")
            (count,) = self.read_fmt(">i")
            if count <= 0:
                return []
            return [self.read_payload(elem_type) for _ in range(count)]
        if tag_type == 10:  # Compound
            out = {}
            while True:
                (child_type,) = self.read_fmt(">b")
                if child_type == 0:
                    break
                name = self.read_string()
                out[name] = self.read_payload(child_type)
            return out
        if tag_type == 11:  # Int_Array
            (n,) = self.read_fmt(">i")
            return list(self.read_fmt(f">{n}i")) if n > 0 else []
        if tag_type == 12:  # Long_Array
            (n,) = self.read_fmt(">i")
            return list(self.read_fmt(f">{n}q")) if n > 0 else []
        raise ValueError(f"Unknown NBT tag type: {tag_type}")


def parse_nbt_bytes(raw: bytes) -> dict:
    """Parse raw (uncompressed or gzipped) Minecraft NBT bytes into Python dicts/lists."""
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    reader = _Reader(raw)
    (root_type,) = reader.read_fmt(">b")
    if root_type != 10:
        raise ValueError(f"Expected root TAG_Compound (10), got {root_type}")
    _root_name = reader.read_string()
    return reader.read_payload(10)


def extract_item_info(raw_item: dict, slot: int = -1) -> dict | None:
    """Normalize a single NBT item compound into compact SkyBlock metadata."""
    if not isinstance(raw_item, dict) or not raw_item:
        return None
    tag = raw_item.get("tag") or {}
    if not isinstance(tag, dict):
        tag = {}
    display = tag.get("display") or {}
    extra = tag.get("ExtraAttributes") or {}
    if not display and not extra:
        return None

    name = strip_mc(display.get("Name") or extra.get("id") or "")
    if not name:
        return None

    lore_raw = display.get("Lore") or []
    lore = [strip_mc(line) for line in lore_raw if strip_mc(line)]

    stars = extra.get("upgrade_level")
    if stars is None:
        stars = extra.get("dungeon_item_level", 0)

    enchants = extra.get("enchantments") if isinstance(extra.get("enchantments"), dict) else {}
    gems_raw = extra.get("gems") if isinstance(extra.get("gems"), dict) else {}
    gems = {}
    for gk, gv in gems_raw.items():
        if gk == "unlocked_slots":
            continue
        if isinstance(gv, dict) and gv.get("quality"):
            gems[gk] = gv["quality"]
        elif isinstance(gv, str):
            gems[gk] = gv

    soulbound = bool(extra.get("donated_museum")) or any("soulbound" in l.lower() for l in lore)

    return {
        "slot": slot,
        "name": name,
        "id": extra.get("id") or "",
        "count": int(raw_item.get("Count", 1) or 1),
        "reforge": extra.get("modifier") or "",
        "stars": int(stars or 0),
        "hpb": int(extra.get("hot_potato_count", 0) or 0),
        "recomb": int(extra.get("rarity_upgrades", 0) or 0),
        "enchants": enchants,
        "gems": gems,
        "soulbound": soulbound,
        "pet_info": extra.get("petInfo") or "",
    }


def decode_inventory_b64(b64_data: str | None) -> list[dict]:
    """Decode a Hypixel SkyBlock base64+gzip NBT inventory string into a list of normalized items."""
    if not b64_data or not isinstance(b64_data, str):
        return []
    cleaned = b64_data.replace("\\u003d", "=")
    raw_bytes = base64.b64decode(cleaned)
    root = parse_nbt_bytes(raw_bytes)
    items_raw = root.get("i") or []
    out = []
    for idx, entry in enumerate(items_raw):
        info = extract_item_info(entry, slot=idx)
        if info:
            out.append(info)
    return out


def format_item_brief(it: dict) -> str:
    """Compact one-line item summary for state.md or sb_inspect.py."""
    parts = [it["name"]]
    if it.get("count", 1) > 1:
        parts[0] += f" x{it['count']}"
    badges = []
    if it.get("stars"):
        badges.append(f"{it['stars']}*")
    if it.get("recomb"):
        badges.append("Recomb")
    if it.get("hpb"):
        badges.append(f"HPB:{it['hpb']}")
    if badges:
        parts.append(f"[{' '.join(badges)}]")
    return " ".join(parts)
