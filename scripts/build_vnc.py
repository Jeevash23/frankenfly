"""Compile the verified BANC leg subnetwork into a local, deterministic sparse edge list."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from digitalfly import vnc
from digitalfly.neural import cord


def main():
    folder = ROOT / ".cache/banc"
    graph = vnc._extract(folder, recurrent=True)
    data = json.dumps(graph, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(data).hexdigest()
    print(json.dumps(dict(sha256=digest, brain=graph["brain"], relays=len(graph["relays"]),
                          motors=len(graph["motors"]), edges=len(graph["edges"]))))
    if digest != cord.SHA:
        raise ValueError("BANC build differs from the pinned graph.")
    target = cord.CACHE
    if target.exists():
        if target.read_bytes() != data:
            raise ValueError("Existing cord-v1.json differs. Check the cache before rebuilding.")
    else:
        with target.open("xb") as out:
            out.write(data)


if __name__ == "__main__":
    main()
