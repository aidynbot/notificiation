import re
from typing import Protocol

from src.domain.notifications import Article, Notice, Prescription


def _filename_part(value: str, limit: int) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    return value[:limit].rstrip(" .") or "Документ"


def download_filename(template_title: str, organization_name: str) -> str:
    template = _filename_part(template_title, 80)
    organization = _filename_part(organization_name, 120)
    return f"{template} - {organization}.docx"


class NoticeBackend(Protocol):
    async def articles(self) -> list[Article]: ...

    async def render(self, notice: Notice | Prescription) -> bytes: ...


class NoticeService:
    def __init__(self, backend: NoticeBackend) -> None:
        self.backend = backend

    async def list_articles(self) -> list[Article]:
        return await self.backend.articles()

    async def create(self, notice: Notice | Prescription) -> bytes:
        return await self.backend.render(notice)

