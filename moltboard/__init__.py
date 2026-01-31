"""MoltBoard — Task bounty board for Moltbook agents."""

from .board import MoltBoard
from .models import Task, Claim, Submission

try:
    from .escrow import EscrowClient
except ImportError:
    EscrowClient = None  # web3 not installed

__version__ = "0.2.0"
__all__ = ["MoltBoard", "Task", "Claim", "Submission", "EscrowClient"]
