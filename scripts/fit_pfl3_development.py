"""Build the five numerical July 1 fits, excluding both sessions of each held fly.

Only for development. The single new-day fit and test have a separate driver.
"""
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

from digitalfly import pfl3_model as model, pfl3_archive as archive  # noqa: E402
from digitalfly.maze import digest  # noqa: E402
from confirm_maze import new  # noqa: E402


def main():
    folder = ROOT / "runs/audit/pfl3-development"
    folder.mkdir(parents=True, exist_ok=True)
    hashes = {name: digest(ROOT / name) for name in (
        "backend/src/digitalfly/pfl3_archive.py", "backend/src/digitalfly/pfl3_features.py",
        "backend/src/digitalfly/pfl3_model.py", "scripts/fit_pfl3_development.py", str(archive.MANIFEST))}
    train = model.prepare(ROOT)
    for fly in archive.EARLY:
        print("Held development fly", fly, flush=True)
        fit = model.fit([r for r in train if r["fly"] != fly])
        new(folder / f"without-{fly}.json", {"files": hashes, "model": fit})
    print("Saved July 1 cross-validation fits.")


if __name__ == "__main__":
    main()
