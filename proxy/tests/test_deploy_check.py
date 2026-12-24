"""The deploy check must wait for the new version, not any healthy one."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app import main

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/wait_for_deploy.sh"


def test_healthz_reports_the_running_build(client, monkeypatch):
    monkeypatch.setattr(main, "BUILD_ID", "123-1")
    response = client.get("/healthz")
    assert response.json() == {"ok": True, "build": "123-1"}
    assert response.headers["cache-control"] == "no-store"


def test_build_id_comes_from_the_deployed_file(tmp_path):
    file = tmp_path / "build-id.txt"
    file.write_text("123-1\n")
    assert main._read_build_id(file) == "123-1"


def test_build_id_is_unknown_without_the_file(tmp_path):
    assert main._read_build_id(tmp_path / "build-id.txt") == "unknown"


def test_build_id_file_sits_beside_the_app_folder():
    assert main.BUILD_ID_FILE == Path(main.__file__).resolve().parents[1] / "build-id.txt"


@pytest.fixture
def run_check():
    """Run the script against a server giving these answers, repeating the last."""
    servers = []

    def run(answers, expected="200-1", attempts=4):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = answers[min(len(seen), len(answers) - 1)]
                seen.append(self.path)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        result = subprocess.run(
            ["bash", str(SCRIPT), f"http://127.0.0.1:{server.server_port}/", expected],
            env={**os.environ, "ATTEMPTS": str(attempts), "INTERVAL": "0"},
            capture_output=True, text=True, timeout=20,
        )
        return result, seen

    yield run
    for server in servers:
        server.shutdown()
        server.server_close()


def build(value):
    return 200, json.dumps({"ok": True, "build": value}, separators=(",", ":"))


def test_check_passes_when_the_new_build_answers(run_check):
    result, seen = run_check([build("200-1")])
    assert result.returncode == 0, result.stderr
    assert seen == ["/healthz"]


def test_check_waits_while_the_old_build_answers(run_check):
    old_without_id = (200, '{"ok":true}')
    result, seen = run_check([old_without_id, build("199-1"), build("200-1")])
    assert result.returncode == 0, result.stderr
    assert len(seen) == 3


def test_check_rides_out_errors_during_the_restart(run_check):
    result, seen = run_check([(503, "starting"), build("200-1")])
    assert result.returncode == 0, result.stderr
    assert len(seen) == 2


def test_check_fails_if_the_old_build_never_goes(run_check):
    result, seen = run_check([build("199-1")], attempts=3)
    assert result.returncode == 1
    assert len(seen) == 3
    assert "::error::" in result.stdout
    assert "199-1" in result.stdout


def test_check_does_not_accept_a_partial_match(run_check):
    result, _ = run_check([build("200-11")], attempts=2)
    assert result.returncode == 1


def test_check_ignores_the_build_in_an_error_response(run_check):
    result, _ = run_check([(500, build("200-1")[1])], attempts=2)
    assert result.returncode == 1


def test_check_refuses_an_empty_expected_id(run_check):
    result, seen = run_check([build("")], expected="")
    assert result.returncode != 0
    assert seen == []
