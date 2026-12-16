import asyncio
import json
import os
import re
from datetime import date, time
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from src.application.notifications import NoticeService, download_filename
from src.domain.notifications import (
    InvalidTemplate,
    Notice,
    Prescription,
    UnknownArticle,
    valid_identifier,
)
from src.infrastructure.notifications.backend import ProcessNoticeBackend

router = APIRouter(prefix="/notifications", tags=["notifications"])
PK_AUTOCOMPLETE_URL = "https://pk.uchet.kz/api/web/company/search/autocomplete/"
PAGE = Path(__file__).resolve().parents[1] / "web" / "static" / "index.html"
DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
REPEAT_NOTICE_CODE = "ruling-190-6-5-3"
_service = NoticeService(
    ProcessNoticeBackend(
        Path(
            os.environ.get(
                "NOTIFICATION_TEMPLATES_DIR",
                str(
                    Path(__file__).resolve().parents[1]
                    / "infrastructure/notifications/templates"
                ),
            )
        )
    )
)


def get_notice_service() -> NoticeService:
    return _service


def _lookup_pk_name(identifier: str) -> str | None:
    query = urlencode({"value": identifier})
    url = f"{PK_AUTOCOMPLETE_URL}?{query}"
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; AutoRPA/1.0)",
            "Accept": "application/json",
            "Accept-Language": "ru-RU,ru;q=0.9",
        },
    )
    with urlopen(request, timeout=12) as response:
        if response.status >= 400:
            raise RuntimeError("Учет.ПК вернул ошибку.")
        payload = json.loads(response.read(1_000_000).decode("utf-8"))
    suggestions = payload if isinstance(payload, list) else [payload]
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        found_identifier = suggestion.get("bin") or suggestion.get("iin") or suggestion.get("iin_bin")
        name = suggestion.get("name_ru") or suggestion.get("name_kz")
        if (
            str(found_identifier or "") == identifier
            and isinstance(name, str)
            and name.strip()
        ):
            return name.strip()[:300]
    return None


@router.get("/organization-name")
async def lookup_organization_name(identifier: str) -> dict[str, str]:
    if not re.fullmatch(r"\d{12}", identifier):
        raise HTTPException(status_code=422, detail="ИИН/БИН должен содержать 12 цифр.")
    try:
        name = await asyncio.to_thread(_lookup_pk_name, identifier)
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail="Не удалось получить подсказку с pk.uchet.kz."
        ) from exc
    if name is None:
        raise HTTPException(status_code=404, detail="Организация с таким ИИН/БИН не найдена на pk.uchet.kz.")
    return {"organization_name": name}


@router.get("", include_in_schema=False)
async def notifications_page() -> FileResponse:
    return FileResponse(PAGE, media_type="text/html; charset=utf-8")


class NoticeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    article: str = Field(
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
        max_length=32,
        examples=["8-1", "8-1-190", "letter-prescription"],
        description=(
            "Код выбранного шаблона из GET /notifications/articles (поле code). "
            "Например: 8-1 — статья 8-1; 8-1-190 — статьи 8-1 и 190. "
            "Для письма-предписания выберите letter-prescription. "
            "Актуальный список вариантов берётся из реестра шаблонов."
        ),
    )
    organization_name: str = Field(min_length=1, max_length=300)
    identifier: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    appointment_date: date
    appointment_time: Annotated[
        time,
        WithJsonSchema(
            {
                "type": "string",
                "pattern": r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$",
                "examples": ["10:00"],
            }
        ),
    ] = Field(
        description="Местное время явки в формате HH:MM, без секунд и часового пояса",
    )
    full_name: str | None = Field(
        default=None, min_length=1, max_length=200, description="ФИО заявителя"
    )
    specialist_name: Literal["М. Әметова", "Д.К. Жалелова"] = Field(
        default="М. Әметова", description="Выбранный специалист"
    )
    protocol_number: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("identifier")
    @classmethod
    def check_identifier(cls, value: str | None) -> str | None:
        if value is not None and not valid_identifier(value):
            raise ValueError("Invalid IIN/BIN checksum")
        return value

    @field_validator("organization_name", "full_name")
    @classmethod
    def plain_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if any(
            ord(char) < 32
            or 0xD800 <= ord(char) <= 0xDFFF
            or ord(char) in (0xFFFE, 0xFFFF, 0x7F)
            for char in value
        ):
            raise ValueError("Control characters are not allowed")
        return value

    @field_validator("protocol_number")
    @classmethod
    def plain_protocol_number(cls, value: str | None) -> str | None:
        if value is not None and any(
            ord(char) < 32
            or 0xD800 <= ord(char) <= 0xDFFF
            or ord(char) in (0xFFFE, 0xFFFF, 0x7F)
            for char in value
        ):
            raise ValueError("Control characters are not allowed")
        return value

    @model_validator(mode="after")
    def require_template_fields(self) -> "NoticeRequest":
        if self.article == REPEAT_NOTICE_CODE:
            if not self.protocol_number:
                raise ValueError("protocol_number is required for ruling-190-6-5-3")
            return self
        if not self.identifier:
            raise ValueError("identifier is required")
        if not self.full_name:
            raise ValueError("full_name is required")
        return self

    @field_validator("appointment_date", mode="before")
    @classmethod
    def iso_date(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
        ):
            raise ValueError("Use YYYY-MM-DD")
        return value

    @field_validator("appointment_time", mode="before")
    @classmethod
    def local_time(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
            raise ValueError("Use local appointment time HH:MM")
        return value


class PrescriptionRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "article": "letter-prescription",
                    "organization_name": "ИП Айдын",
                    "act_number": "Акт-001",
                    "inspection_act_date": "2026-10-20",
                    "prescription_number": "Предписание-001",
                    "prescription_date": "2026-10-07",
                    "deadline_date": "2026-10-16",
                    "address": "г. Астана, ул. Кабанбай батыр, 33, каб. 507",
                    "appointment_date": "2026-10-20",
                    "appointment_time": "10:00",
                }
            ]
        },
    )

    article: Literal["letter-prescription"] = Field(
        description="Выбор шаблона «Письмо предписание» из GET /notifications/articles"
    )
    organization_name: str = Field(min_length=1, max_length=300)
    act_number: str = Field(min_length=1, max_length=100)
    inspection_act_date: date
    prescription_number: str = Field(min_length=1, max_length=100)
    prescription_date: date
    deadline_date: date
    address: str = Field(
        default="г. Астана, ул. Кабанбай батыр, 33, каб. 507",
        min_length=1,
        max_length=300,
    )
    appointment_date: date
    appointment_time: Annotated[
        time,
        WithJsonSchema(
            {
                "type": "string",
                "pattern": r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$",
                "examples": ["10:00"],
            }
        ),
    ] = Field(description="Местное время явки в формате HH:MM")
    specialist_name: Literal["М. Әметова", "Д.К. Жалелова"] = Field(
        default="М. Әметова",
        description="Выбранный специалист. По умолчанию: М. Әметова",
    )

    @field_validator(
        "act_number", "prescription_number", "address", "organization_name"
    )
    @classmethod
    def plain_text(cls, value: str) -> str:
        if any(
            ord(char) < 32
            or 0xD800 <= ord(char) <= 0xDFFF
            or ord(char) in (0xFFFE, 0xFFFF, 0x7F)
            for char in value
        ):
            raise ValueError("Control characters are not allowed")
        return value

    @field_validator(
        "inspection_act_date",
        "prescription_date",
        "deadline_date",
        "appointment_date",
        mode="before",
    )
    @classmethod
    def iso_date(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
        ):
            raise ValueError("Use YYYY-MM-DD")
        return value

    @field_validator("appointment_time", mode="before")
    @classmethod
    def local_time(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
            raise ValueError("Use local appointment time HH:MM")
        return value

    @model_validator(mode="after")
    def ordered_prescription_dates(self) -> "PrescriptionRequest":
        if self.prescription_date > self.deadline_date:
            raise ValueError("prescription_date must be on or before deadline_date")
        return self


class ArticleResponse(BaseModel):
    code: str
    title: str


Service = Annotated[NoticeService, Depends(get_notice_service)]


@router.get("/articles", response_model=list[ArticleResponse])
async def articles(service: Service) -> list[ArticleResponse]:
    try:
        return [
            ArticleResponse(code=item.code, title=item.title)
            for item in await service.list_articles()
        ]
    except InvalidTemplate:
        raise HTTPException(503, "Реестр шаблонов недоступен") from None


@router.post(
    "",
    response_class=Response,
    responses={
        200: {
            "content": {
                DOCX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}
            }
        },
        404: {"description": "Шаблон статьи не найден"},
        503: {"description": "Ошибка конфигурации шаблона"},
    },
)
async def create_notification(
    payload: NoticeRequest | PrescriptionRequest, service: Service
) -> Response:
    try:
        notice = (
            Prescription(**payload.model_dump())
            if isinstance(payload, PrescriptionRequest)
            else Notice(
                **{
                    **payload.model_dump(),
                    "identifier": payload.identifier or "",
                    "full_name": payload.full_name or "",
                }
            )
        )
        articles = await service.list_articles()
        article_title = next(
            (item.title for item in articles if item.code == notice.article), None
        )
        if article_title is None:
            raise UnknownArticle(notice.article)
        content = await service.create(notice)
    except UnknownArticle:
        raise HTTPException(404, "Шаблон для выбранной статьи не найден") from None
    except InvalidTemplate:
        raise HTTPException(
            503, "Шаблон уведомления недоступен или некорректен"
        ) from None
    filename = download_filename(article_title, notice.organization_name)
    return Response(
        content,
        media_type=DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                'attachment; filename="notification.docx"; '
                f"filename*=UTF-8''{quote(filename, safe='')}"
            ),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
