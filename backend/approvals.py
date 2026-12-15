"""Pending approvals. No answer always means no."""
import asyncio
import secrets


class Approvals:
    def __init__(self, timeout: float = 120):
        self.timeout = timeout
        self.pending: dict[str, asyncio.Future] = {}
        self.scopes: dict[str, str] = {}  # "once" or "task", set with the answer

    def create(self) -> str:
        key = secrets.token_hex(16)
        self.pending[key] = asyncio.get_running_loop().create_future()
        return key

    async def wait(self, key: str) -> str:
        """Return "approved", "rejected" or "expired"."""
        try:
            approved = await asyncio.wait_for(self.pending[key], self.timeout)
            return "approved" if approved is True else "rejected"
        except asyncio.TimeoutError:
            return "expired"
        finally:
            self.pending.pop(key, None)

    def decide(self, key: str, approved: bool, scope: str = "once") -> bool:
        future = self.pending.get(key)
        if future is None or future.done():
            return False
        self.scopes[key] = scope if approved and scope == "task" else "once"
        future.set_result(approved)
        return True

    def reject_all(self) -> None:
        """The kill switch: every waiting request becomes a no."""
        for future in list(self.pending.values()):
            if not future.done():
                future.set_result(False)
