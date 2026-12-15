"""Named sets of parts (cell types, or regions), saved on this computer for one circuit each (GET/POST /api/sets,
PUT and DELETE /api/sets/{id}).

A set is what a person highlighted in a brain, given a name, so that experiments can drive, silence or measure it. All
sets live in one file, configs/local/part-sets.json, which git ignores; it is written whole to a new partial file and
renamed into place. Nothing a request names reaches a path: a set's id is made here, and names and parts are only text
inside the file.

A set remembers the hash of its circuit file. When the circuit has changed since, the set is still listed, with the
parts that no longer exist in it, instead of failing.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
from typing import Annotated
from pydantic import Field, ValidationError, field_validator
from digitalfly.api.models import CellTypeName, CircuitName, StrictModel
from digitalfly.data import presets

FILE_NAME = "part-sets.json"
SET_LIMIT = 200  # sets on this computer, over every circuit
PART_LIMIT = 500  # parts in one set
SIZE_LIMIT = 2 << 20  # bytes of the file
NAME_LENGTH = 60
SET_ID = re.compile(r"[a-f0-9]{12}")
# Letters of any script, digits, spaces and common punctuation; no control characters, slashes or angle brackets.
NAME = re.compile(r"[^\x00-\x1f\x7f/\\<>]+")
SetName = Annotated[str, Field(min_length=1, max_length=NAME_LENGTH)]
_lock = threading.Lock()


class SetsRefused(ValueError):
    """A request that cannot be saved as it is (422)."""


class SetsConflict(ValueError):
    """A name already taken, or too many sets (409)."""


class SetsStorageError(OSError):
    """The file cannot be read or written (503)."""


def _plain_name(value: str | None) -> str | None:
    """A name with its spaces tidied, or a ValueError that says what a name may hold."""
    if value is None:
        return None
    value = " ".join(value.split())
    if not value or not NAME.fullmatch(value):
        raise ValueError("A set's name is up to 60 letters, digits, spaces and punctuation, without slashes or "
                         "angle brackets.")
    return value


class PartSetRequest(StrictModel):
    circuit: CircuitName
    name: SetName
    parts: list[CellTypeName] = Field(min_length=1, max_length=PART_LIMIT)

    plain_name = field_validator("name")(classmethod(lambda cls, value: _plain_name(value)))


class PartSetChange(StrictModel):
    """A new name, new parts, or both; what is left out stays."""
    name: SetName | None = None
    parts: list[CellTypeName] | None = Field(default=None, min_length=1, max_length=PART_LIMIT)

    plain_name = field_validator("name")(classmethod(lambda cls, value: _plain_name(value)))


class PartSetStatus(StrictModel):
    circuit_exists: bool
    changed: bool = Field(description="The circuit file's hash differs from the one the set was saved with")
    missing: list[str] = Field(description="Parts the circuit no longer has (checked when it has changed)")


class PartSet(StrictModel):
    id: str
    name: str
    circuit: str
    circuit_sha256: str
    parts: list[str]
    created: str
    updated: str
    status: PartSetStatus


class PartSetList(StrictModel):
    sets: list[PartSet]
    writable: bool


def _path() -> Path:
    return presets.CONFIG_DIR / "local" / FILE_NAME


def writable() -> bool:
    return presets.writable()


def _read() -> list[dict]:
    path = _path()
    if path.is_symlink():
        raise SetsStorageError(f"{path.name} is a link, which Connectarium does not follow. Replace it with a file.")
    if not path.exists():
        return []
    if path.stat().st_size > SIZE_LIMIT:
        raise SetsStorageError(f"{path.name} is larger than {SIZE_LIMIT >> 20} MB.")
    try:
        data = json.loads(path.read_text())
        items = data["sets"]
        assert isinstance(items, list)
        for item in items:
            assert SET_ID.fullmatch(item["id"]) and isinstance(item["parts"], list)
            PartSetRequest.model_validate({k: item[k] for k in ("circuit", "name", "parts")})
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError, AssertionError, ValidationError) as exc:
        raise SetsStorageError(f"The saved sets in {path} cannot be read ({type(exc).__name__}). Move the file "
                               "away to start again; nothing was changed.") from exc
    return items


def _write(items: list[dict]):
    path = _path()
    text = json.dumps({"format": "digitalfly-part-sets", "version": 1, "sets": items}, indent=1,
                      ensure_ascii=False) + "\n"
    if len(text.encode()) > SIZE_LIMIT:
        raise SetsConflict(f"The saved sets would pass {SIZE_LIMIT >> 20} MB. Delete some first.")
    part = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise SetsStorageError(f"{path.name} is a link, which Connectarium does not follow.")
        descriptor, part = tempfile.mkstemp(prefix=f".{FILE_NAME}.", suffix=".part", dir=path.parent)
        with os.fdopen(descriptor, "w") as file:
            file.write(text)
        os.replace(part, path)
    except BaseException as exc:
        if part is not None:
            Path(part).unlink(missing_ok=True)
        if isinstance(exc, OSError) and not isinstance(exc, SetsStorageError):
            raise SetsStorageError(f"Sets cannot be saved in {path.parent}: {exc.strerror or exc}. It must be a "
                                   "folder Connectarium may write.") from exc
        raise


def _circuit(name: str):
    """(hash, set of part names) of a circuit, or (None, None) when it is gone or unreadable."""
    from digitalfly.neural.connectome import load_circuit
    try:
        data = load_circuit(name)
    except (OSError, ValueError):
        return None, None
    return data.sha256, set(data.type_names)


def _checked(circuit: str, parts: list[str]) -> tuple[str, list[str]]:
    """The circuit's hash and the parts, each once, in order. Refuses a missing circuit and unknown parts."""
    sha256, names = _circuit(circuit)
    if sha256 is None:
        raise FileNotFoundError(f"There is no circuit named {circuit}.")
    unique = list(dict.fromkeys(p.strip() for p in parts))
    unknown = [p for p in unique if p not in names]
    if unknown:
        shown = ", ".join(unknown[:5]) + (f" and {len(unknown) - 5} more" if len(unknown) > 5 else "")
        raise SetsRefused(f"The {circuit} circuit has no part named {shown}. Sets hold the circuit's own cell types "
                          "or regions, exactly as it names them.")
    return sha256, unique


def _status(item: dict, cache: dict) -> dict:
    if item["circuit"] not in cache:
        cache[item["circuit"]] = _circuit(item["circuit"])
    sha256, names = cache[item["circuit"]]
    if sha256 is None:
        return {"circuit_exists": False, "changed": True, "missing": list(item["parts"])}
    changed = sha256 != item["circuit_sha256"]
    return {"circuit_exists": True, "changed": changed,
            "missing": [p for p in item["parts"] if p not in names] if changed else []}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_sets(circuit: str | None = None) -> list[dict]:
    with _lock:
        items = _read()
    cache = {}
    return [{**item, "status": _status(item, cache)} for item in items
            if circuit is None or item["circuit"] == circuit]


def _taken(items: list[dict], circuit: str, name: str, other_than: str | None = None):
    if any(i["circuit"] == circuit and i["name"].casefold() == name.casefold() and i["id"] != other_than
           for i in items):
        raise SetsConflict(f"The {circuit} circuit already has a set named {name}. Choose another name.")


def create(request: PartSetRequest) -> dict:
    sha256, parts = _checked(request.circuit, request.parts)
    with _lock:
        items = _read()
        _taken(items, request.circuit, request.name)
        if len(items) >= SET_LIMIT:
            raise SetsConflict(f"{SET_LIMIT} sets are saved already. Delete one first.")
        now = _now()
        item = {"id": secrets.token_hex(6), "name": request.name, "circuit": request.circuit,
                "circuit_sha256": sha256, "parts": parts, "created": now, "updated": now}
        _write([*items, item])
    return {**item, "status": {"circuit_exists": True, "changed": False, "missing": []}}


def change(set_id: str, request: PartSetChange) -> dict:
    """Rename a set, or replace its parts (which re-checks them against the circuit as it is now)."""
    if not SET_ID.fullmatch(set_id):
        raise KeyError(set_id)
    with _lock:
        items = _read()
        found = next((i for i in items if i["id"] == set_id), None)
        if found is None:
            raise KeyError(set_id)
        item = dict(found)
        if request.name is not None:
            _taken(items, item["circuit"], request.name, other_than=set_id)
            item["name"] = request.name
        if request.parts is not None:
            item["circuit_sha256"], item["parts"] = _checked(item["circuit"], request.parts)
        item["updated"] = _now()
        _write([item if i["id"] == set_id else i for i in items])
    return {**item, "status": _status(item, {})}


def delete(set_id: str) -> dict:
    if not SET_ID.fullmatch(set_id):
        raise KeyError(set_id)
    with _lock:
        items = _read()
        if not any(i["id"] == set_id for i in items):
            raise KeyError(set_id)
        _write([i for i in items if i["id"] != set_id])
    return {"deleted": set_id}
