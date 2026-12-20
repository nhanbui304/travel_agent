"""Docker entrypoint for Hugging Face Spaces."""

import os
from pathlib import Path

SECRETS_PATH = Path(".streamlit/secrets.toml")


def write_secrets_if_needed() -> None:
	raw = os.environ.get("STREAMLIT_SECRETS_TOML")
	if not raw or SECRETS_PATH.exists():
		return
	SECRETS_PATH.parent.mkdir(parents=True, exist_ok=True)
	try:
		fd = os.open(
			str(SECRETS_PATH),
			os.O_WRONLY | os.O_CREAT | os.O_EXCL,
			0o600,
		)
	except FileExistsError:
		return
	with os.fdopen(fd, "w", encoding="utf-8") as handle:
		handle.write(raw)


def main() -> None:
	write_secrets_if_needed()
	cmd = [
		"streamlit",
		"run",
		"app.py",
		"--server.port",
		"7860",
		"--server.address",
		"0.0.0.0",
		"--server.headless",
		"true",
		"--server.enableCORS",
		"false",
		"--server.enableXsrfProtection",
		"false",
	]
	os.execvp(cmd[0], cmd)


if __name__ == "__main__":
	main()
