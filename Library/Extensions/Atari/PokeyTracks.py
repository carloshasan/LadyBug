"""PokeyTracks.py
Atari build extensions

Ownership: Encode sparse POKEY sounds, direct channel pointers and zero-terminated tracks.
Dependencies: JSON records in duration, AUDF, AUDC order.
"""

import json
import re
from dataclasses import dataclass

from .Assembly import address_tables, resource


def _unique_keys(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"Duplicate POKEY key {key!r}")
        values[key] = value
    return values


def _sound_suffix(name):
    """Split camel case, acronyms and digit runs into upper-case words."""
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z]|[^A-Za-z]|$)|[A-Z]?[a-z]+|[0-9]+", name)
    return "_".join(words).upper()


def _encode_track(source, name, channel, records):
    label = f"{source}: {name} channel {channel}"
    if not isinstance(records, list) or not records:
        raise ValueError(f"{label} requires a nonempty list of records")
    data = bytearray()
    for index, record in enumerate(records, 1):
        if (
            not isinstance(record, list)
            or len(record) != 3
            or not all(type(value) is int and 0 <= value <= 255 for value in record)
            or record[0] == 0
        ):
            raise ValueError(f"{label} record {index} requires [ticks 1..255, AUDF 0..255, AUDC 0..255]")
        data.extend(record)
    data.append(0)
    return data


@dataclass(frozen=True)
class PokeyTracks:
    channels: int = 4

    def __post_init__(self):
        if type(self.channels) is not int or self.channels < 1:
            raise ValueError("POKEY channel count must be a positive integer")

    def __call__(self, source, base_name):
        sounds = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(sounds, dict) or not sounds:
            raise ValueError(f"{source}: expected named POKEY sounds")
        for name, sound in sounds.items():
            if not isinstance(sound, dict) or sound.keys() != {"id", "channels"}:
                raise ValueError(f"{source}: {name} requires exactly id and channels")
            if type(sound["id"]) is not int:
                raise ValueError(f"{source}: {name} requires an integer sound ID")

        channel_keys = [str(i) for i in range(1, self.channels + 1)]
        base = f"{base_name}__DATA"
        data = bytearray()
        addresses = []
        symbols = {}
        for name, sound in sorted(sounds.items(), key=lambda item: item[1]["id"]):
            if sound["id"] != len(symbols):
                raise ValueError(f"{source}: {name} has ID {sound['id']}, expected {len(symbols)}")
            channels = sound["channels"]
            suffix = _sound_suffix(name)
            if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) or suffix in ("", "COUNT"):
                raise ValueError(f"{source}: invalid or reserved sound name {name!r}")
            symbol = f"{base_name}__SOUND_{suffix}"
            if symbol in symbols:
                raise ValueError(f"{source}: sounds {symbols[symbol]!r} and {name!r} both define {symbol}")
            symbols[symbol] = name
            if not isinstance(channels, dict) or channels.keys() - channel_keys:
                raise ValueError(f"{source}: {name} requires a mapping of POKEY channels 1–{self.channels}")

            for channel in channel_keys:
                if channel not in channels:
                    addresses.append("0")
                    continue
                addresses.append(f"{base}+{len(data)}")
                data.extend(_encode_track(source, name, channel, channels[channel]))

        lines = [
            f"{base_name}__SOUND_COUNT = {len(sounds)}",
            f"{base_name}__CHANNEL_COUNT = {self.channels}",
            f"{base_name}__RECORD_BYTES = 3",
        ]
        lines.extend(f"{symbol} = {sounds[name]['id']}" for symbol, name in symbols.items())
        tables = address_tables(addresses, f"{base_name}__LOW", f"{base_name}__HIGH")
        return resource(base_name, lines, base, data, tables)
