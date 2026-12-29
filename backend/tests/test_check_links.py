"""The weekly check of the pinned downloads (scripts/check_links.py): it reads every list in data/, and only a missing
file or a changed size fails it. Nothing here uses the network."""
import importlib.util
import json
from pathlib import Path
import re
import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_links", ROOT / "scripts/check_links.py")
links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(links)
Answer, Link = links.Answer, links.Link
FILE = Link("https://example.org/a.bin", "list: a.bin", 100)
PAGE = Link("https://example.org/about", "list: a.bin documentation", page=True)


def test_every_download_list_in_the_repository_is_read():
    checked = {link.url: link for link in links.all_links()}
    lists = [p for p in (ROOT / "data").glob("*/*.json") if re.search(
        r'"(sha256|archive_bytes)"', p.read_text()) and p.parent.name not in ("circuits", "examples")]
    assert len(lists) > 25
    for path in lists:
        text = path.read_text()
        named = set(re.findall(r'"url": *"(https?://[^"]+)"', text))
        if "downloads" in path.name:  # these name their files under `source` when they have no `url`
            named |= {e["source"] for e in links.entries(json.loads(text)) if "url" not in e}
        assert named <= set(checked), path
        assert named or not path.name.endswith("downloads.json"), path
    fanc = [link for link in checked.values() if link.where.startswith("data/fanc/downloads.json")]
    assert len(fanc) == 3 and all(link.size for link in fanc)
    assert any(link.where.startswith("scripts/build_circuit.py") and link.size for link in checked.values())
    assert sum(link.size is None and not link.page for link in checked.values()) <= 3


def test_lists_of_one_archive_agree_on_its_size():
    sizes = {}
    for folder in links.FOLDERS:
        for path in (ROOT / "data" / folder).glob("*.json"):
            for link in links.list_links(path, path.name):
                if link.size is not None:
                    sizes.setdefault(link.url, set()).add(link.size)
    assert {url: found for url, found in sizes.items() if len(found) > 1} == {}


@pytest.mark.parametrize("link, answer, word", [
    (FILE, Answer(206, 100), "ok"), (FILE, Answer(200, None), "ok"), (FILE, Answer(206, 99), "FAIL"),
    (FILE, Answer(404, error="Not Found"), "FAIL"), (FILE, Answer(410), "FAIL"), (FILE, Answer(403), "warn"),
    (FILE, Answer(500), "warn"), (FILE, Answer(None, error="timed out"), "warn"), (FILE, Answer(202), "warn"),
    (FILE, Answer(200, 5000, html=True), "warn"),  # a status page is not a changed file
    (PAGE, Answer(200, 5000, html=True), "ok"), (PAGE, Answer(403), "warn"), (PAGE, Answer(404), "warn")])
def test_only_a_missing_file_or_a_changed_size_fails(link, answer, word):
    assert links.verdict(link, answer)[0] == word


def test_a_host_that_is_down_is_left_alone_and_a_passing_error_is_asked_again():
    asked, waits = [], []
    ten = [FILE._replace(url=f"https://example.org/{k}") for k in range(10)]

    def down(url):
        asked.append(url)
        return Answer(503, error="Service Unavailable")
    results = links.check_host(ten, down, waits.append)
    assert len(results) == 10 and {word for _, word, _ in results} == {"warn"}
    assert len(asked) == links.HOST_DOWN * links.TRIES and links.PAUSE_S in waits
    answers = iter([Answer(503), Answer(206, 100)])
    assert links.check_host([FILE], lambda url: next(answers), waits.append) == [(FILE, "ok", "")]


def test_the_exit_code_is_for_missing_files_only(monkeypatch, capsys):
    monkeypatch.setattr(links, "all_links", lambda: [FILE, PAGE])
    monkeypatch.setattr(links.time, "sleep", lambda seconds: None)
    for answer, code in ((Answer(503), 0), (Answer(404), 1)):
        monkeypatch.setattr(links, "check_host", lambda some, a=answer: [(k, *links.verdict(k, a)) for k in some])
        assert links.main([]) == code
    assert "1 warnings, 1 gone or changed" in capsys.readouterr().out
