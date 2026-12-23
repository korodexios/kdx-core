"""The chassis log file handler: rotates by size, follows an outside rename, owner-only."""

from __future__ import annotations

import contextlib
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from ..constants import TAG_NOTE
from ..owner_only import private_file, private_parents


class ReopeningRotatingFileHandler(RotatingFileHandler):
    """Rotating file handler that notices an externally rotated log file.

    'kdx logs --rotate' renames the log file from another process while the
    chassis keeps its descriptor open. Without this handler the chassis would
    keep appending into the archive. The handler compares the file behind its
    stream with the file at the configured path and reopens when they diverge.

    The first record worth a folder makes the log folder: a one-shot command that only says it
    started and stopped leaves nothing behind in a folder it was merely run in.
    """

    _told = False

    def emit(self, record: logging.LogRecord) -> None:
        folder = Path(self.baseFilename).parent
        if self.stream is None and not folder.is_dir():
            if record.levelno < logging.WARNING:
                return
            try:
                private_parents(folder)
            except OSError as exc:  # the console still has the line; say why the file has not
                if not self._told:
                    self._told = True
                    sys.stderr.write(f"{TAG_NOTE} no log file: {folder}: {exc.strerror}\n")
                return
        super().emit(record)

    def _externally_rotated(self) -> bool:
        stream = self.stream
        if stream is None:
            return False
        try:
            path_stat = os.stat(self.baseFilename)
        except OSError:
            return True
        try:
            stream_stat = os.fstat(stream.fileno())
        except OSError:
            return True
        return (path_stat.st_dev, path_stat.st_ino, path_stat.st_size) != (
            stream_stat.st_dev,
            stream_stat.st_ino,
            stream_stat.st_size,
        )

    def _open(self) -> Any:  # owner-only before the first line: a line may quote a secret
        private_file(self.baseFilename)
        return super()._open()

    def shouldRollover(self, record: logging.LogRecord) -> bool:
        if self._externally_rotated():
            return True
        return bool(super().shouldRollover(record))

    def doRollover(self) -> None:
        if self._externally_rotated():
            # The operator renamed the log file: drop the archive descriptor and
            # open a fresh file at the configured path, renaming nothing.
            stream = self.stream
            if stream is not None:
                with contextlib.suppress(OSError):
                    stream.close()
            self.stream = None
            self._open()
            return
        super().doRollover()
