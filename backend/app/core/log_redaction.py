"""Redaction of identifiers in log records (access logs and our own logs).

Uvicorn's access logger emits ``'%s - "%s %s HTTP/%s" %d'`` with the full request
path (including the query string) as an argument. Session-scoped routes put the
session UUID in the path (``/sessions/{id}/...``) or the query
(``?session_id=...``), so access logs would otherwise record which session made
which request.

The filter keeps what operators need (method, route shape, status, timing) and
replaces:
  * every UUID              -> ``:id``
  * every query value       -> ``<redacted>`` (parameter NAMES are kept)
  * bearer-like credentials (``vs_...``) anywhere in the message -> ``vs_<redacted>``

It is attached to the ``uvicorn.access`` logger at app creation (after uvicorn
configured logging, so it is not replaced). Set ``ACCESS_LOG_REDACTION=false``
only for local debugging.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import parse_qsl

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_CREDENTIAL = re.compile(r"\bvs_[A-Za-z0-9_-]{8,}")


def redact_path(path: str) -> str:
    """Redact a request path (with optional query string)."""
    base, sep, query = path.partition("?")
    base = _UUID.sub(":id", base)
    base = _CREDENTIAL.sub("vs_<redacted>", base)
    if not sep:
        return base
    names = [name for name, _ in parse_qsl(query, keep_blank_values=True)]
    if not names and query:
        return f"{base}?<redacted>"
    return base + "?" + "&".join(f"{name}=<redacted>" for name in names)


def redact_text(text: str) -> str:
    return _CREDENTIAL.sub("vs_<redacted>", _UUID.sub(":id", text))


class RedactingFilter(logging.Filter):
    """Rewrites record args/message in place; never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) >= 3:
                args = list(record.args)
                args[2] = redact_path(str(args[2]))
                record.args = tuple(args)
            elif record.args:
                if isinstance(record.args, tuple):
                    record.args = tuple(redact_text(a) if isinstance(a, str) else a for a in record.args)
            if isinstance(record.msg, str):
                record.msg = redact_text(record.msg)
        except Exception:  # noqa: BLE001 - redaction must never break logging
            record.msg, record.args = "log record redacted (formatting failed)", ()
        return True


_FILTER = RedactingFilter()


def install_log_redaction(logger_names: tuple[str, ...] = ("uvicorn.access", "uvicorn.error", "app")) -> None:
    """Idempotently attach the redacting filter to the given loggers.

    Logger filters are NOT inherited by child loggers, so every already-created
    ``app.*`` logger is covered too. Call again after lazy imports.
    """
    names = set(logger_names)
    names.update(
        n for n in logging.root.manager.loggerDict
        if any(n.startswith(prefix + ".") for prefix in logger_names)
    )
    for name in names:
        logger = logging.getLogger(name)
        if _FILTER not in logger.filters:
            logger.addFilter(_FILTER)
