"""Structured logging engine: diagnostics on stderr, clean stdout for the UI."""

from __future__ import annotations

from .engine import (
    JsonFormatter,
    KdxLogger,
    LoggerFactory,
    TextFormatter,
    build_logger,
    close_logger,
    ensure_utf8_streams,
    resolve_level,
    rotate_log,
)
from .rotating import ReopeningRotatingFileHandler

__all__ = [
    "JsonFormatter",
    "KdxLogger",
    "LoggerFactory",
    "ReopeningRotatingFileHandler",
    "TextFormatter",
    "build_logger",
    "close_logger",
    "ensure_utf8_streams",
    "resolve_level",
    "rotate_log",
]
