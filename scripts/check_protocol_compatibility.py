#!/usr/bin/env python3
"""Check the installed schema without opening an account or session."""
import argparse
import json
from pathlib import Path


def check(requirements_only=False):
    requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
    expected = next(line.split("==", 1)[1].strip()
                    for line in requirements.read_text().splitlines()
                    if line.startswith("telethon=="))
    if tuple(int(part) for part in expected.split(".")) < (1, 46, 0):
        raise ValueError("telegram_protocol_downgrade_rejected")
    if requirements_only:
        return {"compatible": True, "expected": expected,
                "requirements_only": True, "session_opened": False}

    import telethon
    from telethon.tl.alltlobjects import LAYER, tlobjects

    required = {0x1D73E7EA: "Messages", 0x7AD15240: "Channel"}
    constructors = {hex(key): getattr(tlobjects.get(key), "__name__", None)
                    for key in required}
    compatible = (telethon.__version__ == expected and LAYER >= 233
                  and all(constructors[hex(key)] == name for key, name in required.items()))
    return {"compatible": compatible, "expected": expected,
            "installed": telethon.__version__, "layer": LAYER,
            "constructors": constructors, "session_opened": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements-only", action="store_true")
    args = parser.parse_args()
    try:
        result = check(requirements_only=args.requirements_only)
    except (ImportError, OSError, StopIteration, ValueError) as error:
        result = {"compatible": False, "error_type": type(error).__name__,
                  "session_opened": False}
    print(json.dumps(result))
    raise SystemExit(0 if result["compatible"] else 1)
