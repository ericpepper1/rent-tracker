"""Importing this package registers every platform module."""
from .base import PLATFORMS, Listing  # noqa: F401
from . import camden, jonah, entrata, simpson, rentcast  # noqa: F401  -- add new platform modules here
