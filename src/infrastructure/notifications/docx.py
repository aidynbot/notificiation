"""Trusted local DOCX templates; no macros, evaluation or remote template loading."""

import json
import re
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import cast
from xml.dom.minidom import Document, Element, parseString
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

from src.domain.notifications import (
    Article,
    InvalidTemplate,
    Notice,
    Prescription,
    UnknownArticle,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SLOTS = frozenset(
    {
        "organization_name",
        "identifier",
        "appointment_date",
        "appointment_time",
        "full_name",
        "specialist_name",
    }
)
REPEAT_NOTICE_SLOTS = frozenset(
    {
        "organization_name",
        "appointment_date",
        "appointment_time",
        "protocol_number",
        "specialist_name",
    }
)
KAZAKH_NOTICE_SLOTS = SLOTS
KAZAKH_NOTICE_CODES = frozenset(
    {
        "8-1-kz",
        "8-1-190-5-3-kz",
        "190-5-3-kz",
        "193-4-kaz",
        "30-kz",
    }
)
PRESCRIPTION_SLOTS = frozenset(
    {
        "organization_name",
        "act_number",
        "inspection_act_date",
        "prescription_number",
        "prescription_date",
        "deadline_date",
        "address",
        "appointment_date",
        "appointment_time",
        "specialist_name",
    }
)
TOKEN = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)
KAZAKH_MONTHS_LOCATIVE = (
    "қаңтарда",
    "ақпанда",
    "наурызда",
    "сәуірде",
    "мамырда",
    "маусымда",
    "шілдеде",
    "тамызда",
    "қыркүйекте",
    "қазанда",
    "қарашада",
    "желтоқсанда",
)


def registry(root: Path) -> dict[str, tuple[Article, Path]]:
    try:
        data = json.loads((root / "registry.json").read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise TypeError
        result: dict[str, tuple[Article, Path]] = {}
        for entry in data:
            code, title, filename = entry["code"], entry["title"], entry["template"]
            if not all(isinstance(item, str) for item in (code, title, filename)):
                raise ValueError
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", code) or not title.strip():
                raise ValueError
            path = (root / filename).resolve()
            if (
                code in result
                or not path.is_relative_to(root.resolve())
                or path.suffix.lower() != ".docx"
                or not path.is_file()
            ):
                raise ValueError
            result[code] = (Article(code, title), path)
        return result
    except (OSError, ValueError, KeyError, TypeError):
        raise InvalidTemplate("Invalid notice template registry") from None


def text_of(node: Element) -> str:
    return "".join(
        child.data for child in node.childNodes if child.nodeType == child.TEXT_NODE
    )


def set_text(node: Element, value: str) -> None:
    for child in list(node.childNodes):
        node.removeChild(child)
    assert node.ownerDocument is not None
    node.appendChild(node.ownerDocument.createTextNode(value))
    node.setAttribute("xml:space", "preserve")


def paragraph_nodes(doc: Document) -> list[list[Element]]:
    groups: list[list[Element]] = []
    for paragraph in doc.getElementsByTagNameNS(W, "p"):
        nodes = []
        for node in paragraph.getElementsByTagNameNS(W, "t"):
            parent = node.parentNode
            while parent is not None and not (
                parent.nodeType == parent.ELEMENT_NODE
                and cast(Element, parent).namespaceURI == W
                and cast(Element, parent).localName == "p"
            ):
                parent = parent.parentNode
            if parent is paragraph:
                nodes.append(node)
        groups.append(nodes)
    return groups


def replace_matches(
    nodes: list[Element], replacements: list[tuple[int, int, str]]
) -> None:
    """Replace right-to-left across split Word runs, retaining run properties."""
    for start, end, replacement in reversed(replacements):
        offset = 0
        inserted = False
        for node in nodes:
            text = text_of(node)
            node_end = offset + len(text)
            if offset < end and node_end > start:
                left, right = max(0, start - offset), min(len(text), end - offset)
                set_text(
                    node,
                    text[:left] + (replacement if not inserted else "") + text[right:],
                )
                inserted = True
            offset = node_end


def parse_xml(raw: bytes) -> Document:
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise InvalidTemplate("DTD and entities are not supported")
    return parseString(raw)


def format_date(value: date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]} {value.year} года"


def format_appointment_date(value: date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]}"


def format_kazakh_appointment_date(value: date) -> str:
    return (
        f"{value.year} жылғы {value.day} "
        f"{KAZAKH_MONTHS_LOCATIVE[value.month - 1]}"
    )


def render_template(path: Path, notice: Notice | Prescription) -> bytes:
    if isinstance(notice, Prescription):
        values = {
            "organization_name": notice.organization_name,
            "act_number": notice.act_number,
            "inspection_act_date": format_date(notice.inspection_act_date),
            "prescription_number": notice.prescription_number,
            "prescription_date": format_date(notice.prescription_date),
            "deadline_date": format_date(notice.deadline_date),
            "address": notice.address,
            "appointment_date": format_appointment_date(notice.appointment_date),
            "appointment_time": notice.appointment_time.strftime("%H:%M"),
            "specialist_name": notice.specialist_name,
        }
        required_slots = PRESCRIPTION_SLOTS
    else:
        kazakh_notice = notice.article in KAZAKH_NOTICE_CODES
        values = {
            "organization_name": notice.organization_name,
            "identifier": notice.identifier,
            "appointment_date": (
                format_kazakh_appointment_date(notice.appointment_date)
                if kazakh_notice
                else format_date(notice.appointment_date)
            ),
            "appointment_time": notice.appointment_time.strftime("%H:%M"),
            "full_name": notice.full_name,
            "protocol_number": notice.protocol_number or "",
            "specialist_name": notice.specialist_name,
        }
        required_slots = (
            REPEAT_NOTICE_SLOTS
            if notice.article == "ruling-190-6-5-3"
            else KAZAKH_NOTICE_SLOTS
            if notice.article in KAZAKH_NOTICE_CODES
            else SLOTS
        )
    try:
        output = BytesIO()
        with ZipFile(path) as source, ZipFile(output, "w") as target:
            if not {"word/document.xml", "word/settings.xml"}.issubset(
                source.namelist()
            ):
                raise InvalidTemplate("Missing DOCX parts")
            found: set[str] = set()
            for info in source.infolist():
                raw = source.read(info.filename)
                if info.filename.startswith("word/") and info.filename.endswith(".xml"):
                    doc = parse_xml(raw)
                    changed = False
                    for nodes in paragraph_nodes(doc):
                        text = "".join(text_of(node) for node in nodes)
                        matches = list(TOKEN.finditer(text))
                        # Malformed/unsupported placeholders fail before substituting user data.
                        remainder = TOKEN.sub("", text)
                        if "{{" in remainder or "}}" in remainder:
                            raise InvalidTemplate("Malformed template placeholder")
                        replacements = []
                        for match in matches:
                            key = match.group(1)
                            if key not in required_slots:
                                raise InvalidTemplate("Unknown template placeholder")
                            found.add(key)
                            replacements.append(
                                (match.start(), match.end(), values[key])
                            )
                        if replacements:
                            replace_matches(nodes, replacements)
                            changed = True
                    if info.filename == "word/settings.xml":
                        settings = doc.documentElement
                        assert settings is not None
                        for name in ("documentProtection", "writeProtection"):
                            for child in list(settings.getElementsByTagNameNS(W, name)):
                                assert child.parentNode is not None
                                child.parentNode.removeChild(child)
                        protection = doc.createElementNS(W, "w:writeProtection")
                        protection.setAttributeNS(W, "w:recommended", "1")
                        settings.insertBefore(protection, settings.firstChild)
                        changed = True
                    if changed:
                        raw = doc.toxml(encoding="UTF-8")
                target.writestr(info, raw)
            if found != required_slots:
                raise InvalidTemplate("Missing required template placeholders")
        return output.getvalue()
    except InvalidTemplate:
        raise
    except (OSError, BadZipFile, ExpatError, ValueError, KeyError):
        # Do not expose paths, XML content or input values in API/worker exceptions.
        raise InvalidTemplate("Cannot generate notice from template") from None


def create_notice(root: Path, notice: Notice | Prescription) -> bytes:
    entry = registry(root).get(notice.article)
    if entry is None:
        raise UnknownArticle("No template for the selected article")
    return render_template(entry[1], notice)
