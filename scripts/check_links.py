"""Check that every pinned download is still served at its recorded size, without downloading it.

    python3 scripts/check_links.py                # every link, as the weekly workflow does (links.yml)
    python3 scripts/check_links.py --per-host 2   # the first two links of each host
    python3 scripts/check_links.py --list         # print the links and sizes, ask nothing

The links are those of every download list and recording manifest under data/ and the sources of
scripts/build_circuit.py. Each file gets a one-byte range request. The check fails when a file is gone (404 or 410) or
its size changed, because a fresh checkout can then no longer fetch it. Anything else that goes wrong (a server error,
a refusal, a web page in place of the file, a documentation page) says nothing about the file, so it is a warning.
A host that does not serve three links in a row is left alone for the rest of the run.

Uses only the Python standard library, so it needs no environment.
"""
import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time
from typing import NamedTuple
import urllib.error
import urllib.request
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("atlas", "banc", "connectomes", "fanc", "malecns", "recordings")  # below data/, those with download lists
GONE, REFUSED = (404, 410), (401, 403)
TRIES, RETRY_S, PAUSE_S, HOST_DOWN = 3, 10, 1, 3


class Link(NamedTuple):
    url: str
    where: str
    size: int | None = None
    page: bool = False  # a documentation page, not a file


class Answer(NamedTuple):
    status: int | None  # None: no HTTP answer
    size: int | None = None
    html: bool = False
    error: str = ""


def address(entry: dict) -> str | None:
    """The download URL of an entry, under either name the lists use. A `source` can also be a file name or a record."""
    return next((v for v in (entry.get("url"), entry.get("source"))
                 if isinstance(v, str) and v.startswith(("http://", "https://"))), None)


def entries(document) -> list[dict]:
    """The files a list names: a plain list, an object with a `files` list, or an object whose own `source` is the one
    archive its records are read from."""
    if isinstance(document, list):
        return [e for e in document if isinstance(e, dict) and address(e)]
    if not isinstance(document, dict):
        return []
    files = [e for e in document.get("files") or [] if isinstance(e, dict) and address(e)]
    source = document.get("source")
    return files or [e for e in (source, document) if isinstance(e, dict) and address(e)][:1]


def whole_size(entry: dict) -> int | None:
    """The size of the whole file at the URL. Members read out of an archive record their own size too."""
    if any(k in entry for k in ("offset", "start", "archive_bytes")):
        return entry.get("archive_bytes")
    return entry.get("upstream_bytes", entry.get("bytes", entry.get("size")))


def list_links(path: Path, name: str) -> list[Link]:
    out = []
    for entry in entries(json.loads(path.read_text())):
        where = f"{name}: {entry.get('name') or entry.get('file') or 'archive'}"
        out.append(Link(address(entry), where, whole_size(entry)))
        if "documentation" in entry:
            out.append(Link(entry["documentation"], f"{where} documentation", page=True))
    return out


def builder_links() -> list[Link]:
    """The builder's SOURCES table, read without importing the script (it needs pyarrow)."""
    tree = ast.parse((ROOT / "scripts/build_circuit.py").read_text())
    table = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                 and any(getattr(target, "id", None) == "SOURCES" for target in node.targets))
    out = []
    for source in ast.walk(table):
        if not isinstance(source, ast.Dict):
            continue
        entry = {k.value: v.value for k, v in zip(source.keys, source.values)
                 if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)}
        if "url" in entry:
            where = f"scripts/build_circuit.py: {entry.get('name', 'source')}"
            out.append(Link(entry["url"], where, whole_size(entry)))
            if "documentation" in entry:
                out.append(Link(entry["documentation"], f"{where} documentation", page=True))
    return out


def all_links() -> list[Link]:
    """Every link once. Entries that share an archive share its URL."""
    found = {}
    lists = sorted(p for folder in FOLDERS for p in (ROOT / "data" / folder).glob("*.json"))
    for link in [*(link for path in lists for link in list_links(path, str(path.relative_to(ROOT)))), *builder_links()]:
        if link.url not in found or (found[link.url].size is None and link.size is not None):
            found[link.url] = link
    return list(found.values())


def probe(url: str) -> Answer:
    request = urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": "digitalfly-link-check"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read(1)  # a server that ignores Range still sends only what is read
            total = (response.headers.get("Content-Range") or "").rpartition("/")[2]
            if not total.isdigit() and response.status == 200:
                total = response.headers.get("Content-Length") or ""
            return Answer(response.status, int(total) if total.isdigit() else None,
                          response.headers.get_content_type() == "text/html")
    except urllib.error.HTTPError as error:
        return Answer(error.code, error=str(error))
    except OSError as error:  # URLError and timeouts included
        return Answer(None, error=str(error) or type(error).__name__)


def verdict(link: Link, answer: Answer) -> tuple[str, str]:
    """("ok", "warn" or "FAIL", why)."""
    if answer.status not in (200, 206):
        why = answer.error or f"answered {answer.status}"
        return ("FAIL" if answer.status in GONE and not link.page else "warn"), why
    if link.page:
        return "ok", ""
    if answer.html:
        return "warn", "answered with a web page in place of the file"
    if link.size and answer.size is not None and answer.size != link.size:
        return "FAIL", f"size {answer.size:,}, recorded {link.size:,}"
    return "ok", ""


def outage(answer: Answer) -> bool:
    return answer.status is None or answer.status >= 500 or answer.status == 429


def check_host(links: list[Link], ask=probe, sleep=time.sleep) -> list[tuple[Link, str, str]]:
    """The verdicts on one host's links, asked one after another with a pause between them."""
    out, silent = [], 0
    for k, link in enumerate(links):
        if silent == HOST_DOWN:
            out += [(rest, "warn", "not checked, the host did not serve the links before it") for rest in links[k:]]
            break
        if k:
            sleep(PAUSE_S)
        for attempt in range(TRIES):
            if attempt:
                sleep(RETRY_S)
            answer = ask(link.url)
            if not outage(answer):
                break
        # A refusal, or a web page in place of a file (a status page), is the host's trouble too.
        trouble = outage(answer) or answer.status in REFUSED or (answer.html and not link.page)
        silent = silent + 1 if trouble else 0
        out.append((link, *verdict(link, answer)))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--per-host", type=int, metavar="N", help="Check only the first N links of each host")
    parser.add_argument("--list", action="store_true", help="Print the links and recorded sizes, and ask nothing")
    args = parser.parse_args(argv)
    hosts = {}
    for link in all_links():
        hosts.setdefault(urlsplit(link.url).netloc, []).append(link)
    if args.per_host:
        hosts = {host: links[:args.per_host] for host, links in hosts.items()}
    if args.list:
        for link in (link for links in hosts.values() for link in links):
            print(f"{'page' if link.page else link.size or 'no size'}  {link.url}  ({link.where})")
        return 0
    counts = {"ok": 0, "warn": 0, "FAIL": 0}
    with ThreadPoolExecutor(max_workers=len(hosts)) as pool:  # hosts side by side, each host's links in turn
        for results in pool.map(check_host, hosts.values()):
            for link, word, why in results:
                counts[word] += 1
                line = f"{link.url} ({link.where}){': ' + why if why else ''}"
                print(f"{word:4} {line}", flush=True)
                if word != "ok" and os.environ.get("GITHUB_ACTIONS"):
                    print(f"::{'error' if word == 'FAIL' else 'warning'}::{line}", flush=True)
    print(f"{counts['ok']} links as recorded, {counts['warn']} warnings, {counts['FAIL']} gone or changed")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
