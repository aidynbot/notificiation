from datetime import date, time
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from src.domain.notifications import Notice
from src.infrastructure.notifications.docx import (
    KAZAKH_NOTICE_CODES,
    format_kazakh_appointment_date,
    registry,
    render_template,
)


@pytest.mark.parametrize(
    ("appointment_date", "expected"),
    [
        (date(2026, 1, 3), "2026 жылғы 3 қаңтарда"),
        (date(2026, 4, 20), "2026 жылғы 20 сәуірде"),
        (date(2026, 12, 31), "2026 жылғы 31 желтоқсанда"),
    ],
)
def test_kazakh_appointment_date_uses_locative_month(
    appointment_date: date, expected: str
) -> None:
    assert format_kazakh_appointment_date(appointment_date) == expected


@pytest.mark.parametrize("article", ["8-1-kz", "8-1-190-5-3-kz"])
def test_new_kazakh_templates_use_kazakh_appointment_date(article: str) -> None:
    notice = Notice(
        article=article,
        organization_name="ТОО Пример",
        identifier="123456789012",
        appointment_date=date(2026, 4, 20),
        appointment_time=time(10, 0),
        full_name="А. Пример",
    )
    templates_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "infrastructure"
        / "notifications"
        / "templates"
    )
    template_path = registry(templates_dir)[article][1]
    result = render_template(template_path, notice)

    with ZipFile(BytesIO(result)) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "2026 жылғы 20 сәуірде" in xml
    assert "{{appointment_date}}" not in xml


def test_registry_includes_new_kazakh_templates() -> None:
    templates_dir = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "infrastructure"
        / "notifications"
        / "templates"
    )
    entries = registry(templates_dir)

    assert {"8-1-kz", "8-1-190-5-3-kz"} <= KAZAKH_NOTICE_CODES
    assert {"8-1-kz", "8-1-190-5-3-kz"} <= entries.keys()
