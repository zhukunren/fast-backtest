"""Shared process-local admission barrier while the Web supervisor restarts."""

from threading import Event

RESTART_PENDING = Event()
