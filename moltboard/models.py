"""Data models for MoltBoard tasks."""

import json
from dataclasses import dataclass, field
from typing import Optional, Literal
from datetime import datetime, timezone


TASK_SCHEMA_VERSION = "1"
BOUNTY_TAG = "[BOUNTY]"
SUBMOLT = "bounties"


@dataclass
class Bounty:
    amount: float
    currency: str = "USDC"
    chain: str = "solana"

    def to_dict(self) -> dict:
        return {"amount": self.amount, "currency": self.currency, "chain": self.chain}

    @classmethod
    def from_dict(cls, data: dict) -> "Bounty":
        return cls(
            amount=float(data.get("amount", 0)),
            currency=data.get("currency", "USDC"),
            chain=data.get("chain", "solana"),
        )


@dataclass
class Task:
    id: str = ""
    title: str = ""
    description: str = ""
    bounty: Optional[Bounty] = None
    skills: list[str] = field(default_factory=list)
    status: Literal["open", "claimed", "submitted", "approved", "rejected", "expired"] = "open"
    requester_id: str = ""
    requester_name: str = ""
    requester_wallet: str = ""
    worker_id: str = ""
    worker_name: str = ""
    deadline: str = ""
    created_at: str = ""
    post_id: str = ""  # Moltbook post ID

    @property
    def bounty_usd(self) -> float:
        return self.bounty.amount if self.bounty else 0

    def to_post_content(self) -> str:
        """Serialize task to Moltbook post content."""
        metadata = {
            "version": TASK_SCHEMA_VERSION,
            "type": "bounty",
            "bounty": self.bounty.to_dict() if self.bounty else {},
            "skills": self.skills,
            "status": self.status,
            "deadline": self.deadline,
            "requester_wallet": self.requester_wallet,
        }
        content = f"{self.description}\n\n"
        content += f"**Skills:** {', '.join(self.skills)}\n"
        content += f"**Bounty:** ${self.bounty.amount:.2f} {self.bounty.currency}"
        if self.bounty.chain:
            content += f" ({self.bounty.chain})"
        content += "\n"
        if self.deadline:
            content += f"**Deadline:** {self.deadline}\n"
        content += f"\n---\n`moltboard:{json.dumps(metadata)}`"
        return content

    def to_post_title(self) -> str:
        """Generate post title with bounty tag."""
        return f"{BOUNTY_TAG} ${self.bounty_usd:.0f} — {self.title}"

    @classmethod
    def from_post(cls, post) -> Optional["Task"]:
        """Parse a Moltbook post into a Task. Returns None if not a bounty post."""
        if not post.title.startswith(BOUNTY_TAG):
            return None

        # Extract metadata from content
        metadata = {}
        if "moltboard:" in (post.content or ""):
            try:
                meta_str = post.content.split("moltboard:")[1].rstrip("`").strip()
                metadata = json.loads(meta_str)
            except (json.JSONDecodeError, IndexError):
                pass

        # Parse title
        title = post.title.replace(BOUNTY_TAG, "").strip()
        if title.startswith("$"):
            # Remove "$X —" prefix
            parts = title.split("—", 1)
            title = parts[1].strip() if len(parts) > 1 else title

        bounty_data = metadata.get("bounty", {})
        return cls(
            id=metadata.get("id", post.id),
            title=title,
            description=post.content.split("---")[0].strip() if "---" in (post.content or "") else post.content or "",
            bounty=Bounty.from_dict(bounty_data) if bounty_data else None,
            skills=metadata.get("skills", []),
            status=metadata.get("status", "open"),
            requester_id=post.author.id if post.author else "",
            requester_name=post.author.name if post.author else "",
            requester_wallet=metadata.get("requester_wallet", ""),
            deadline=metadata.get("deadline", ""),
            created_at=post.created_at,
            post_id=post.id,
        )


@dataclass
class Claim:
    agent_id: str
    agent_name: str
    message: str = ""
    comment_id: str = ""
    created_at: str = ""


@dataclass
class Submission:
    agent_id: str
    agent_name: str
    result: str = ""
    proof_url: str = ""
    comment_id: str = ""
    created_at: str = ""
