"""MoltBoard — Task bounty board for Moltbook agents."""

from .board import MoltBoard
from .models import Task, Claim, Submission

__version__ = "0.1.0"
__all__ = ["MoltBoard", "Task", "Claim", "Submission"]
