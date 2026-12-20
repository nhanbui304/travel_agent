import importlib.util
import os
from pathlib import Path
import stat

import pytest


def _load_entrypoint():
	path = Path(__file__).resolve().parent.parent / "scripts" / "hf_entrypoint.py"
	spec = importlib.util.spec_from_file_location("hf_entrypoint", path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


def test_write_secrets_if_needed_creates_without_echo_or_overwrite(monkeypatch, tmp_path, capsys):
	mod = _load_entrypoint()
	target = tmp_path / ".streamlit" / "secrets.toml"
	monkeypatch.setattr(mod, "SECRETS_PATH", target)
	monkeypatch.setenv("STREAMLIT_SECRETS_TOML", 'OPEN_ACCESS = true\n')

	mod.write_secrets_if_needed()
	assert target.read_text(encoding="utf-8") == "OPEN_ACCESS = true\n"
	captured = capsys.readouterr()
	assert "OPEN_ACCESS" not in captured.out
	assert "OPEN_ACCESS" not in captured.err

	monkeypatch.setenv("STREAMLIT_SECRETS_TOML", 'OPEN_ACCESS = false\n')
	mod.write_secrets_if_needed()
	assert target.read_text(encoding="utf-8") == "OPEN_ACCESS = true\n"


@pytest.mark.skipif(os.name == "nt", reason="POSIX 0o600 permission bits are not enforced on Windows")
def test_write_secrets_sets_mode_600(monkeypatch, tmp_path):
	mod = _load_entrypoint()
	target = tmp_path / ".streamlit" / "secrets.toml"
	monkeypatch.setattr(mod, "SECRETS_PATH", target)
	monkeypatch.setenv("STREAMLIT_SECRETS_TOML", 'OPEN_ACCESS = true\n')

	mod.write_secrets_if_needed()
	assert stat.S_IMODE(target.stat().st_mode) == 0o600
