"""Keep the test suite independent of the developer's local configuration.

``app.config.Settings`` loads ``.env.example`` and then the untracked repo-root
``.env``. A developer ``.env`` with e.g. ``MEDIA_STREAMING_ENABLED=true`` and
``LIVEKIT_ROOM_CONTROL=livekit`` used to change defaults under test and made
unrelated tests fail. ``make_hermetic`` (called from ``conftest.py`` before the
app is imported):

* points ``Settings`` at ``.env.example`` only, so the root ``.env`` is never read;
* removes settings variables from the process environment (e.g. exported in
  the shell). Filesystem locators (model paths/dirs, executables, Piper
  voices) are kept: they change nothing unless a provider is switched on, and
  opt-in real-model tests need them. URLs, keys and secrets (which do change
  behaviour, e.g. ``livekit_is_configured``) are kept only for the opt-in
  real LiveKit run (``LIVEKIT_INTEGRATION=1``).

Tests that need a setting still use ``monkeypatch.setenv`` as before.
Set ``VIEWSENSE_TEST_USE_DOTENV=1`` to opt back into reading the root ``.env``
(local cross-stack checks such as ``test_b3_cross_stack_conventions.py``).
"""

from __future__ import annotations

import os
from collections.abc import MutableMapping
from pathlib import Path

OPT_IN_VAR = "VIEWSENSE_TEST_USE_DOTENV"
_LOCATOR_SUFFIXES = ("_PATH", "_DIR", "_EXECUTABLE")
_LOCATOR_PREFIXES = ("PIPER_VOICE_",)
_CREDENTIAL_SUFFIXES = ("_URL", "_KEY", "_SECRET")
_CREDENTIAL_OPT_IN = "LIVEKIT_INTEGRATION"


def settings_env_names(settings_cls) -> set[str]:
    names = set()
    for name, field in settings_cls.model_fields.items():
        names.add((field.alias or name).upper())
    return names


def is_locator(name: str) -> bool:
    return name.endswith(_LOCATOR_SUFFIXES) or name.startswith(_LOCATOR_PREFIXES)


def make_hermetic(
    settings_cls,
    repo_root: Path,
    environ: MutableMapping[str, str] = os.environ,
) -> list[str]:
    """Ignore ``repo_root/.env`` and clear behaviour env vars. Returns the cleared names."""
    if environ.get(OPT_IN_VAR, "").strip() == "1":
        return []
    settings_cls.model_config["env_file"] = (repo_root / ".env.example",)
    keep_credentials = environ.get(_CREDENTIAL_OPT_IN, "").strip() == "1"
    cleared = []
    for name in sorted(settings_env_names(settings_cls)):
        if keep_credentials and name.endswith(_CREDENTIAL_SUFFIXES):
            continue
        if name in environ and not is_locator(name):
            environ.pop(name)
            cleared.append(name)
    return cleared
