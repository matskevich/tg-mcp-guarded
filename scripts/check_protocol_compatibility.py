#!/usr/bin/env python3
"""Check the installed schema without opening an account or session."""
import json
from pathlib import Path


def check():
    import telethon
    from telethon.tl.alltlobjects import LAYER, tlobjects

    requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
    expected = next(line.split("==", 1)[1].strip()
                    for line in requirements.read_text().splitlines()
                    if line.startswith("telethon=="))
    required = {0x1D73E7EA: "Messages", 0x7AD15240: "Channel"}
    constructors = {hex(key): getattr(tlobjects.get(key), "__name__", None)
                    for key in required}
    compatible = (telethon.__version__ == expected and LAYER >= 233
                  and all(constructors[hex(key)] == name for key, name in required.items()))
    return {"compatible": compatible, "expected": expected,
            "installed": telethon.__version__, "layer": LAYER,
            "constructors": constructors, "session_opened": False}


if __name__ == "__main__":
    try:
        result = check()
    except (ImportError, OSError, StopIteration, ValueError) as error:
        result = {"compatible": False, "error_type": type(error).__name__,
                  "session_opened": False}
    print(json.dumps(result))
    raise SystemExit(0 if result["compatible"] else 1)
