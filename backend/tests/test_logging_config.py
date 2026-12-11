"""
Tests for app/logging_config.py.
"""

import logging

from app.config import Settings
from app.logging_config import configure_logging


def test_attaches_a_handler_and_sets_the_configured_level():
    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    for h in original_handlers:
        root.removeHandler(h)
    root.setLevel(logging.WARNING)

    try:
        configure_logging(Settings(log_level="DEBUG"))
        assert len(root.handlers) == 1
        assert root.level == logging.DEBUG
    finally:
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in original_handlers:
            root.addHandler(h)
        root.setLevel(original_level)


def test_is_idempotent_does_not_add_a_second_handler_on_a_repeat_call():
    root = logging.getLogger()
    original_handlers = list(root.handlers)
    for h in original_handlers:
        root.removeHandler(h)

    try:
        configure_logging(Settings(log_level="INFO"))
        configure_logging(Settings(log_level="INFO"))
        assert len(root.handlers) == 1
    finally:
        for h in list(root.handlers):
            root.removeHandler(h)
        for h in original_handlers:
            root.addHandler(h)
