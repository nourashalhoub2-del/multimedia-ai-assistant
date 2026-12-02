"""One bounded local OCR child: a slow native call cannot hold the RTC/API GIL.

Only one frame may be outstanding. After a deadline, its reply is discarded;
new frames are refused until that native call finishes. No pixels touch disk.
"""
from __future__ import annotations

import logging
import multiprocessing
import threading
import time
from pathlib import Path

from app.services.vision.pipeline import StepTimeout
from app.services.vision.providers import ProviderUnavailable

logger = logging.getLogger(__name__)


def _serve(connection, config, factory):
    try:
        if factory is None:
            from app.services.vision.adapters import PaddleOcrEngine
            factory = PaddleOcrEngine
        engine = factory(**config)
        while True:
            command, serial, image, languages = connection.recv()
            if command == "close":
                break
            try:
                result = engine.warmup(image) if command == "warmup" else engine.read(image, languages)
                connection.send((serial, True, result))
            except Exception as exc:
                connection.send((serial, False, type(exc).__name__))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        try:
            connection.send((0, False, type(exc).__name__))
        except (EOFError, BrokenPipeError, OSError):
            pass
    finally:
        connection.close()


class ProcessOcrEngine:
    name = "paddleocr"

    def __init__(self, *, frame_timeout: float = 2.5, factory=None, **config):
        self._config = config
        self._factory = factory
        self._timeout = frame_timeout
        self._lock = threading.Lock()
        self._process = None
        self._connection = None
        self._serial = 0
        self._pending = None
        self._priority = 0  # Read text calls currently waiting for the child
        self._priority_lock = threading.Lock()
        self.languages = frozenset({config.get("language", "en")})
        if config.get("secondary_rec_model_dir"):
            self.languages |= {"ar", "en"}
        self.model_version = "paddleocr-process:" + Path(config.get("rec_model_dir", "local")).name

    def _start(self):
        if self._process is not None:
            return
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        self._process = context.Process(target=_serve, args=(child, self._config, self._factory),
                                        name="viewsense-ocr", daemon=True)
        self._connection = parent
        self._process.start()
        child.close()

    def _request(self, command, image, languages, timeout, wait_pending=False):
        # Read text (wait_pending) has priority: while one is waiting, background
        # frame OCR is not sent to the child, and a background call already
        # waiting for its reply hands over the lock (its result is discarded).
        if wait_pending:
            with self._priority_lock:
                self._priority += 1
            try:
                return self._locked_request(command, image, languages, timeout, True)
            finally:
                with self._priority_lock:
                    self._priority -= 1
        if self._priority:
            raise StepTimeout()  # Read text pending: skip this background frame
        return self._locked_request(command, image, languages, timeout, False)

    def _wait_reply(self, timeout, wait_pending):
        """Poll for the child's reply; background callers yield to Read text."""
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            if self._connection.poll(min(0.05, remaining)):
                return True
            if not wait_pending and self._priority:
                return False

    def _locked_request(self, command, image, languages, timeout, wait_pending):
        started = time.monotonic()
        if not self._lock.acquire(timeout=timeout):
            raise StepTimeout()
        try:
            self._start()
            if self._pending is not None:
                # Background frames give up at once; an explicit Read text waits
                # (within its own budget) for the old call to finish, then reads.
                wait = max(0.0, timeout - (time.monotonic() - started)) if wait_pending else 0
                if not self._connection.poll(wait):
                    raise StepTimeout()  # previous frame still owns the child
                self._connection.recv()  # discard a timed-out capture, never relabel it
                self._pending = None
            if not self._process.is_alive():
                raise ProviderUnavailable("OCR worker stopped", reason="ocr_worker_stopped")
            self._serial += 1
            serial = self._serial
            self._pending = serial
            self._connection.send((command, serial, image, languages))
            remaining = max(0, timeout - (time.monotonic() - started))
            if not self._wait_reply(remaining, wait_pending):
                raise StepTimeout()
            reply, ok, result = self._connection.recv()
            self._pending = None
            if not ok or reply != serial:
                raise ProviderUnavailable("OCR worker unavailable", reason="ocr_worker_failed")
            return result
        except StepTimeout:
            raise
        except (EOFError, BrokenPipeError, OSError) as exc:
            raise ProviderUnavailable("OCR worker stopped", reason="ocr_worker_stopped") from exc
        finally:
            self._lock.release()

    def warmup(self, image):
        timings = self._request("warmup", image, self.languages, 180.0) or {}
        for language, elapsed in timings.items():
            logger.warning("vision_warmup_ocr language=%s elapsed_ms=%.2f", language, elapsed)

    def read(self, image, languages):
        return self.read_with_timeout(image, languages, timeout=self._timeout)

    def read_with_timeout(self, image, languages, *, timeout, wait_pending=False):
        return self._request("read", image, languages, timeout or self._timeout, wait_pending)

    def close(self):
        process, self._process = self._process, None
        if process is not None:
            if process.is_alive():
                process.terminate()
            process.join(timeout=2)
        if self._connection is not None:
            self._connection.close()
            self._connection = None
