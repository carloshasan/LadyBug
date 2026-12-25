"""Assembly.py
Atari build extensions

Ownership: Pair packed bytes with ca65 metadata, payload labels and relocatable pointer tables.
Dependencies: Standard Python only.
"""


def resource(name, metadata, base, data, tables=()):
    """Place the entire payload once, followed by any offset symbols and pointer tables."""
    placement = [f"{base}:", f'        .incbin "{name}.bin"', *tables]
    return "\n".join(metadata) + "\n", "\n".join(placement) + "\n", bytes(data)


def address_tables(addresses, low, high):
    """Emit matching ca65 pointer tables with the supplied labels."""
    for name, directive in ((low, ".lobytes"), (high, ".hibytes")):
        yield name + ":"
        for start in range(0, len(addresses), 8):
            yield f"        {directive} " + ", ".join(addresses[start : start + 8])
