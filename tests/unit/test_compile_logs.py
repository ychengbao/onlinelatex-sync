"""Compile logs and PDF diagnostics, without a live account."""

import pytest
import responses
from click.testing import CliRunner

from olsync import olsync as cli
from olsync.olclient import BASE_URL, OverleafClient

LOG = b"This is pdfTeX\r\nLaTeX Warning: Citation undefined.\r\n! Undefined control sequence.\r\nl.7 \\oops\r\n./main.tex:9: Missing $ inserted.\r\n"


@pytest.fixture
def build(monkeypatch):
    client = OverleafClient({"onlatex.sid": "test"}, "csrf")
    monkeypatch.setattr(cli, "load_client", lambda *args: client)
    with responses.RequestsMock() as mock:

        def prepare(status="failure", log=LOG, code=200):
            mock.post(BASE_URL + "/api/project", json={"projects": [{"name": "Paper", "id": "p1"}]})
            outputs = []
            if log is not None:
                outputs.append({"type": "log", "path": "output.log", "url": "/build/output.log"})
                mock.get(
                    BASE_URL + "/build/output.log",
                    body=log,
                    status=code,
                    match=[responses.matchers.query_param_matcher({"compileGroup": "standard", "clsiserverid": "s1"})],
                )
            mock.post(
                BASE_URL + "/project/p1/compile",
                json={"status": status, "compileGroup": "standard", "clsiServerId": "s1", "outputFiles": outputs},
            )

        yield prepare


def run(*args):
    return CliRunner().invoke(cli.main, [*args, "-n", "Paper"])


def test_full_log_is_clean_stdout(build):
    build("success", b"first\r\nlast\xff")
    result = run("logs")
    assert result.exit_code == 0, result.output
    assert result.stdout_bytes == b"first\r\nlast\xff"


def test_save_failed_log(build, tmp_path):
    build()
    path = tmp_path / "main.log"
    result = run("logs", "-o", str(path))
    assert result.exit_code == 1
    assert path.read_bytes() == LOG
    assert "failure" in result.output


@pytest.mark.parametrize("args", [("logs", "--errors"), ("download",)])
def test_failed_build_diagnostics(build, args):
    build()
    result = run(*args)
    assert result.exit_code == 1
    assert "Undefined control sequence" in result.output
    assert "l.7" in result.output
    assert "main.tex:9:" in result.output
    assert "Warning" not in result.output


def test_pdf_with_recoverable_tex_errors(build):
    build("success", LOG)
    result = run("logs")
    assert result.stdout_bytes == LOG
    assert result.exit_code == 1
    assert "TeX errors" in result.output


def test_no_errors(build):
    build("success", b"LaTeX Warning: Citation undefined.\n")
    result = run("logs", "--errors")
    assert result.exit_code == 0
    assert result.stdout_bytes == b""


def test_missing_log_preserves_output(build, tmp_path):
    build("timedout", None)
    path = tmp_path / "old.log"
    path.write_bytes(b"old")
    result = run("logs", "-o", str(path))
    assert result.exit_code == 1
    assert "timedout" in result.output
    assert path.read_bytes() == b"old"


def test_failed_log_request_keeps_compile_status(build):
    build("failure", code=404)
    result = run("download")
    assert result.exit_code == 1
    assert "compile status: failure" in result.output
    assert "404" in result.output
