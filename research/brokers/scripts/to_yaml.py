"""Minimal JSON->YAML writer (stdlib only) for the example profile."""

import json
import sys
from pathlib import Path

JsonDict = dict[str, object]


def scal(v: object) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    s = str(v)
    if (
        s == ""
        or any(ch in s for ch in ":#{}[],&*!|>'\"%@`")
        or s.strip() != s
        or s.lower() in ("null", "true", "false", "yes", "no")
        or s[:1] in "-?"
    ):
        return json.dumps(s)
    return s


def dump(v: object, ind: int = 0) -> list[str]:
    pad = "  " * ind
    out = []
    if isinstance(v, dict):
        for k, x in v.items():
            if isinstance(x, (dict, list)) and x:
                out.append(f"{pad}{scal(k)}:")
                out += dump(x, ind + 1)
            elif isinstance(x, (dict, list)):
                out.append(
                    f"{pad}{scal(k)}: " + ("{}" if isinstance(x, dict) else "[]")
                )
            else:
                out.append(f"{pad}{scal(k)}: {scal(x)}")
    elif isinstance(v, list):
        for x in v:
            if isinstance(x, (dict, list)) and x:
                sub = dump(x, ind + 1)
                sub[0] = pad + "- " + sub[0].lstrip()
                out += sub
            else:
                out.append(f"{pad}- {scal(x)}")
    return out


src, dst = Path(sys.argv[1]), Path(sys.argv[2])
with src.open() as fh:
    data = json.load(fh)
with dst.open("w") as fh:
    fh.write("\n".join(dump(data)) + "\n")
