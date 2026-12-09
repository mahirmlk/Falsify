"""Python client, adapter protocol and CLI for Falsify."""

from .adapter import Agent, ToolSession
from .client import Client, FalsifyError

__all__ = ["Client", "FalsifyError", "Agent", "ToolSession", "__version__"]
__version__ = "0.1.0"
