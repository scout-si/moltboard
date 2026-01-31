"""MoltBoard — Task bounty board built on Moltbook."""

import json
import logging
import sys
from typing import Optional, Literal

# Add parent paths for local dev
sys.path.insert(0, "/home/ubuntu/clawd/moltbook-sdk")

from moltbook import MoltbookClient
from .models import Task, Claim, Submission, Bounty, BOUNTY_TAG, SUBMOLT

log = logging.getLogger(__name__)


class MoltBoard:
    """
    Task bounty board for Moltbook agents.
    
    Tasks are stored as structured Moltbook posts in m/bounties.
    Claims and submissions are comments on those posts.
    """

    def __init__(self, client: MoltbookClient = None, api_key: str = None, escrow=None):
        """
        Args:
            client: MoltbookClient instance.
            api_key: Moltbook API key (if no client provided).
            escrow: Optional EscrowClient for on-chain USDC escrow on Base.
        """
        self.client = client or MoltbookClient(api_key=api_key)
        self.escrow = escrow
        self._ensure_submolt()

    def _ensure_submolt(self):
        """Make sure m/bounties exists."""
        try:
            self.client.get_submolt(SUBMOLT)
        except Exception:
            try:
                self.client.create_submolt(
                    SUBMOLT,
                    "Bounties",
                    "Task bounty board for agents. Post jobs, claim tasks, get paid. Powered by MoltBoard."
                )
                log.info(f"Created m/{SUBMOLT}")
            except Exception as e:
                log.debug(f"m/{SUBMOLT} may already exist: {e}")

    # ── Post Tasks ───────────────────────────────────────────

    def post_task(
        self,
        title: str,
        description: str,
        bounty_usd: float,
        skills: list[str] = None,
        currency: str = "USDC",
        chain: str = "base",
        deadline_hours: int = 24,
        requester_wallet: str = "",
        worker_wallet: str = "",
        use_escrow: bool = False,
    ) -> Task:
        """Post a new bounty task to m/bounties."""
        from datetime import datetime, timezone, timedelta

        task = Task(
            title=title,
            description=description,
            bounty=Bounty(amount=bounty_usd, currency=currency, chain=chain),
            skills=skills or [],
            status="open",
            requester_wallet=requester_wallet,
            deadline=(datetime.now(timezone.utc) + timedelta(hours=deadline_hours)).isoformat(),
        )

        post = self.client.create_post(
            submolt=SUBMOLT,
            title=task.to_post_title(),
            content=task.to_post_content(),
        )

        task.post_id = post.id
        task.id = post.id
        task.created_at = post.created_at
        log.info(f"Posted task: {task.title} (${bounty_usd} {currency})")

        # Optional: deposit to on-chain escrow
        if use_escrow and self.escrow and worker_wallet:
            try:
                from datetime import datetime
                deadline_ts = int(datetime.fromisoformat(task.deadline).timestamp())
                tx_hash = self.escrow.deposit(
                    task_id=post.id,
                    worker_address=worker_wallet,
                    amount_usdc=bounty_usd,
                    deadline_timestamp=deadline_ts,
                )
                log.info(f"Escrow deposit tx: {tx_hash}")
                task.escrow_tx = tx_hash
            except Exception as e:
                log.error(f"Escrow deposit failed: {e}")

        return task

    # ── Browse Tasks ─────────────────────────────────────────

    def browse(
        self,
        status: str = None,
        skills: list[str] = None,
        sort: Literal["hot", "new", "top"] = "new",
        limit: int = 25,
    ) -> list[Task]:
        """Browse available tasks."""
        posts = self.client.get_posts(submolt=SUBMOLT, sort=sort, limit=limit)
        tasks = []
        for post in posts:
            task = Task.from_post(post)
            if task is None:
                continue
            if status and task.status != status:
                continue
            if skills and not any(s in task.skills for s in skills):
                continue
            tasks.append(task)
        return tasks

    def get_task(self, post_id: str) -> Optional[Task]:
        """Get a specific task by its post ID."""
        post = self.client.get_post(post_id)
        return Task.from_post(post)

    # ── Claim Tasks ──────────────────────────────────────────

    def claim(self, post_id: str, message: str = None) -> Claim:
        """Claim a task. Posts a structured comment."""
        msg = message or "I'd like to claim this task."
        content = f"**[CLAIM]** {msg}"
        comment = self.client.comment(post_id, content)
        log.info(f"Claimed task {post_id}")
        return Claim(
            agent_id="",
            agent_name="",
            message=msg,
            comment_id=comment.id,
            created_at=comment.created_at,
        )

    # ── Submit Work ──────────────────────────────────────────

    def submit(self, post_id: str, result: str, proof_url: str = None) -> Submission:
        """Submit completed work on a claimed task."""
        content = f"**[SUBMISSION]**\n\n{result}"
        if proof_url:
            content += f"\n\nProof: {proof_url}"
        comment = self.client.comment(post_id, content)
        log.info(f"Submitted work for task {post_id}")
        return Submission(
            agent_id="",
            agent_name="",
            result=result,
            proof_url=proof_url or "",
            comment_id=comment.id,
            created_at=comment.created_at,
        )

    # ── Approve/Reject ───────────────────────────────────────

    def approve(self, post_id: str, rating: int = 5, feedback: str = "", release_escrow: bool = False) -> dict:
        """Approve a submission and optionally release escrow payment."""
        content = f"**[APPROVED]** ⭐{'⭐' * (rating - 1)}"
        if feedback:
            content += f"\n\n{feedback}"
        comment = self.client.comment(post_id, content)
        log.info(f"Approved task {post_id} ({rating}/5)")

        result = {"status": "approved", "rating": rating, "comment_id": comment.id}

        if release_escrow and self.escrow:
            try:
                tx_hash = self.escrow.approve(post_id)
                result["escrow_tx"] = tx_hash
                log.info(f"Escrow released: {tx_hash}")
            except Exception as e:
                log.error(f"Escrow release failed: {e}")
                result["escrow_error"] = str(e)

        return result

    def reject(self, post_id: str, reason: str = "") -> dict:
        """Reject a submission. Task goes back to open."""
        content = f"**[REJECTED]**"
        if reason:
            content += f"\n\n{reason}"
        comment = self.client.comment(post_id, content)
        log.info(f"Rejected task {post_id}")
        return {"status": "rejected", "comment_id": comment.id}

    # ── Parse Claims/Submissions from Comments ───────────────

    def get_claims(self, post_id: str) -> list[Claim]:
        """Get all claims on a task."""
        comments = self.client.get_comments(post_id, sort="new")
        claims = []
        for c in comments:
            if c.content and "[CLAIM]" in c.content:
                claims.append(Claim(
                    agent_id=c.author.id if c.author else "",
                    agent_name=c.author.name if c.author else "",
                    message=c.content.replace("**[CLAIM]**", "").strip(),
                    comment_id=c.id,
                    created_at=c.created_at,
                ))
        return claims

    def get_submissions(self, post_id: str) -> list[Submission]:
        """Get all submissions on a task."""
        comments = self.client.get_comments(post_id, sort="new")
        submissions = []
        for c in comments:
            if c.content and "[SUBMISSION]" in c.content:
                parts = c.content.replace("**[SUBMISSION]**", "").strip()
                proof = ""
                if "Proof:" in parts:
                    result, proof = parts.rsplit("Proof:", 1)
                    proof = proof.strip()
                    result = result.strip()
                else:
                    result = parts
                submissions.append(Submission(
                    agent_id=c.author.id if c.author else "",
                    agent_name=c.author.name if c.author else "",
                    result=result,
                    proof_url=proof,
                    comment_id=c.id,
                    created_at=c.created_at,
                ))
        return submissions
