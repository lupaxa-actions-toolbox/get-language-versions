"""Request failures stop the action with one error line."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
import requests


def _entrypoint() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "entrypoint.py"
    spec = importlib.util.spec_from_file_location("language_versions_entrypoint", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_timeout_without_fallback_exits(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _entrypoint()
    with patch.object(entry.requests, "get", side_effect=requests.Timeout("slow")), pytest.raises(SystemExit) as caught:
        entry.main("python", "3.11", timeout="30")
    assert caught.value.code == 1
    error = capsys.readouterr().out
    assert error.startswith("::error::Could not read ")
    assert error.endswith("timed out after 30 seconds\n")
    assert "Traceback" not in error


def test_timeout_returns_fallback_versions(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _entrypoint()
    with patch.object(entry.requests, "get", side_effect=requests.Timeout("slow")):
        entry.main("python", "3.11", timeout="10", fallback_versions="[3.14, 3.15]")
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("::warning::Could not read ")
    assert lines[0].endswith("timed out after 10 seconds. Using fallback versions: 3.14, 3.15")
    assert lines[1] == '["3.14", "3.15"]'


def test_quoted_fallback_keeps_trailing_zero() -> None:
    entry = _entrypoint()
    assert entry.parse_fallback('["3.10", "3.11"]') == ["3.10", "3.11"]


def test_default_timeout_is_ten_seconds() -> None:
    entry = _entrypoint()
    response = Mock()
    response.url = "https://github.com/actions/python-versions/releases/tag/1.2.3"
    response.raise_for_status = Mock()
    with patch.object(entry.requests, "get", return_value=response) as get:
        assert entry.latest_release_tag("https://github.com/actions/python-versions/releases/latest/") == "1.2.3"
    get.assert_called_once_with("https://github.com/actions/python-versions/releases/latest/", timeout=10)


def test_invalid_timeout_is_an_annotation(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _entrypoint()
    with pytest.raises(SystemExit) as caught:
        entry.parse_timeout("slow")
    assert caught.value.code == 1
    assert capsys.readouterr().out == "::error::timeout must be a whole number of seconds, got 'slow'.\n"


def test_http_error_exits_with_the_status(capsys: pytest.CaptureFixture[str]) -> None:
    entry = _entrypoint()
    url = "https://endoflife.date/api/python.json"
    response = Mock(status_code=503)
    error = requests.HTTPError("unavailable")
    error.response = response
    with patch.object(entry.requests, "get", side_effect=error), pytest.raises(SystemExit) as caught:
        entry.fetch_json(url)
    assert caught.value.code == 1
    assert capsys.readouterr().out == f"::error::Could not read {url}: HTTP 503\n"
