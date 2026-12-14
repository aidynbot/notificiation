"""Picklable document worker and local template catalog entry points."""

from pathlib import Path

from src.domain.notifications import Article, Notice, Prescription
from src.infrastructure.notifications.docx import create_notice, registry


def list_articles(root: str) -> list[Article]:
    return [article for article, _ in registry(Path(root)).values()]


def generate_notice(root: str, notice: Notice | Prescription) -> bytes:
    return create_notice(Path(root), notice)
