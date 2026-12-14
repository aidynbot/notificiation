import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from anyio import CapacityLimiter, to_thread

from src.domain.notifications import Article, Notice, Prescription
from src.workers.notifications import generate_notice, list_articles


def _render_in_process(root: str, notice: Notice | Prescription) -> bytes:
    # Run pool management in a thread: Windows SelectorEventLoop (Uvicorn
    # --reload / --workers) does not implement asyncio subprocess transports.
    # The request owns the pool, so worker shutdown also completes on errors.
    with ProcessPoolExecutor(
        max_workers=1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        return pool.submit(generate_notice, root, notice).result()


class ProcessNoticeBackend:
    def __init__(self, root: Path) -> None:
        self.root = str(root)
        self.limiter = CapacityLimiter(2)

    async def articles(self) -> list[Article]:
        # Registry lookup is only small-file I/O, not DOCX processing.
        return await to_thread.run_sync(list_articles, self.root)

    async def render(self, notice: Notice | Prescription) -> bytes:
        return await to_thread.run_sync(
            _render_in_process,
            self.root,
            notice,
            limiter=self.limiter,
        )
