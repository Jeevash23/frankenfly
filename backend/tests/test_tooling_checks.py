"""Setup checks (scripts/doctor.py) on Python versions and an unwanted frontend build, what setup.sh downloads, and
byte ranges from a server that ignores them."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pytest
from digitalfly.data.downloads import DownloadError, fetch_bytes

ROOT = Path(__file__).resolve().parents[2]


def load_doctor():
    spec = importlib.util.spec_from_file_location("doctor", ROOT / "scripts/doctor.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("version, status", [((3, 12, 9), "ok"), ((3, 13, 1), "info"), ((3, 14, 0), "info"),
                                             ((3, 11, 9), "fail"), ((3, 15, 0), "fail")])
def test_doctor_accepts_the_supported_python_versions(version, status, monkeypatch, capsys):
    doctor = load_doctor()
    monkeypatch.setattr(doctor, "VENV_PYTHON", Path(sys.executable))
    monkeypatch.setattr(doctor, "venv", lambda code, *args, **kwargs: {"python": list(version), "installed": {}})
    assert doctor.check_python() is not None
    line = capsys.readouterr().out
    assert line.startswith(f"[{status:^4}] Python") and doctor.failures == (["Python"] if status == "fail" else []), line
    if status == "info":
        assert "FlyVis is unavailable" in line and "PYTHON_BIN=/path/to/python3.12" in line
    if status == "fail":
        assert "3.12, 3.13 or 3.14" in line


def test_doctor_does_not_fail_backend_only_setups_on_a_stale_frontend_build(tmp_path, monkeypatch, capsys):
    doctor = load_doctor()
    (tmp_path / "frontend/dist").mkdir(parents=True)
    (tmp_path / "frontend/src").mkdir()
    (tmp_path / "frontend/dist/index.html").write_text("<html></html>")
    os.utime(tmp_path / "frontend/dist/index.html", (1e9, 1e9))
    (tmp_path / "frontend/src/main.ts").write_text("// newer than the build")
    monkeypatch.setattr(doctor, "ROOT", tmp_path)
    monkeypatch.setattr(doctor, "BACKEND_ONLY", True)
    doctor.check_frontend()
    out = capsys.readouterr().out
    assert doctor.failures == [] and out.startswith("[info] Frontend build") and "--backend-only" in out, out
    monkeypatch.setattr(doctor, "BACKEND_ONLY", False)
    doctor.check_frontend()
    assert doctor.failures == ["Frontend build"]  # without --backend-only a stale build still fails


class WholeFile(BaseHTTPRequestHandler):
    """A server that ignores Range and always sends the whole file."""
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "1000")
        self.end_headers()
        self.wfile.write(bytes(1000))


def test_an_open_byte_range_from_a_server_without_ranges_fails_in_one_line():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), WholeFile)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/data.bin"
    try:
        with pytest.raises(DownloadError, match=r"does not serve byte ranges \(asked for bytes 100-\)\.$"):
            fetch_bytes(url, 100, None, log=None)
        with pytest.raises(DownloadError, match=r"\(asked for bytes 100-199\)\.$"):
            fetch_bytes(url, 100, 200, log=None)
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_setup_fetches_the_recording_size_it_promises(tmp_path):
    """Runs setup.sh with a stand-in for the environment's Python, which records the scripts it is asked to run."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/setup.sh", tmp_path / "scripts/setup.sh")
    (tmp_path / "data").symlink_to(ROOT / "data")
    python = tmp_path / "backend/.venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text(f"""#!/bin/sh
case "$1 $2" in
  "-c "*flygym*) exit 0 ;;
  "-c "*) exec {sys.executable} "$@" ;;
  *fetch_recording.py*) echo "$@" >> {tmp_path}/fetched ;;
esac
""")
    python.chmod(0o755)
    setup = ["sh", str(tmp_path / "scripts/setup.sh")]
    subprocess.run([*setup, "--backend-only", "--with", "recording"], check=True, capture_output=True, timeout=60)
    names = [line.split()[1] for line in (tmp_path / "fetched").read_text().splitlines()]
    sizes = {r["name"]: r["bytes"] for r in json.loads((ROOT / "data/recordings/downloads.json").read_text())}
    usage = subprocess.run([*setup, "--help"], check=True, capture_output=True, text=True, timeout=60).stdout
    promised = int(re.search(r"^ +recording .*\((\d+) MB\)$", usage, re.M).group(1))
    assert round(sum(sizes[name] for name in names) / 1e6) == promised, f"{len(names)} files"


def test_checks_of_finished_studies_say_what_is_missing(tmp_path):
    """In a checkout without the local results, each of the nine gives the same plain message and names its page."""
    (tmp_path / "backend").mkdir()
    for name in ("backend/src", "data", "docs"):
        (tmp_path / name).symlink_to(ROOT / name)
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts")
    # Each module resolves its own files below the root the script passes on.
    toolkit = [sys.executable, str(tmp_path / "scripts/toolkit.py")]
    usage = subprocess.run([*toolkit, "--help"], capture_output=True, text=True, timeout=120).stdout
    names = ["maze-study", "leg-response", "leg-voltage", "leg-vibration", "spike-latency", "pfl3-steering",
             "imaging-clock", "relay-map", "odor-rank"]
    running = [subprocess.Popen([*toolkit, name], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
               for name in names]
    for name, process in zip(names, running):
        out, err = process.communicate(timeout=120)
        assert process.returncode == 1 and not out, err
        assert err.startswith(f"{name} checks a finished study and cannot run here. Missing "), err
        assert err.count("not in the repository") == 1 and err.count("docs/") == 1 and "Error" not in err, err
        page = re.search(r"(docs/[A-Z0-9-]+\.md) describes the study\.$", err.strip())
        assert page and (ROOT / page.group(1)).is_file(), err
        assert re.search(rf"^ +{name}\s+Finished study: ", usage, re.M), name
