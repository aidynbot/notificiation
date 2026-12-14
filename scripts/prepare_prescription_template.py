"""Adapt the existing local prescription letter without changing its source file."""

import argparse
import re
from pathlib import Path
from zipfile import ZipFile

from src.infrastructure.notifications.docx import (
    PRESCRIPTION_SLOTS,
    TOKEN,
    paragraph_nodes,
    parse_xml,
    replace_matches,
    text_of,
)

MONTH = r"(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)"
DATE = rf"(?:\d{{1,2}}\s+{MONTH}\s+\d{{4}}\s+года?|\d{{1,2}}[./]\d{{1,2}}[./]\d{{4}})"


def replace_one(
    text: str, pattern: str, value: str
) -> tuple[str, tuple[int, int, str]]:
    matches = list(re.finditer(pattern, text, flags=re.IGNORECASE))
    if len(matches) != 1:
        raise ValueError(
            "Source document does not match the expected prescription template"
        )
    match = matches[0]
    return text, (match.start(), match.end(), value)


def prepare(source: Path, output: Path) -> None:
    if source.resolve() == output.resolve():
        raise ValueError("Keep the original reference unchanged")
    with ZipFile(source) as archive:
        doc = parse_xml(archive.read("word/document.xml"))
        paragraphs = paragraph_nodes(doc)
        if len(paragraphs) <= 25:
            raise ValueError(
                "Source document does not match the expected prescription template"
            )
        edits: dict[int, list[tuple[int, int, str]]] = {}
        texts = ["".join(text_of(node) for node in nodes) for nodes in paragraphs]

        # Recipient line contains source-specific company information.
        if not texts[17].startswith("ТОО "):
            raise ValueError("Expected recipient organization line was not found")
        edits[17] = [(0, len(texts[17]), "{{organization_name}}")]

        def add(index: int, pattern: str, replacement: str) -> None:
            _, edit = replace_one(texts[index], pattern, replacement)
            edits.setdefault(index, []).append(edit)

        add(
            19,
            r"^Актом №\s*.*?\s+от\s+.*?(?=\s+Департаментом)",
            "Актом № {{act_number}} от {{inspection_act_date}}",
        )
        add(
            19,
            rf"ТОО\s+.*?было внесено предписание об устранении нарушений\s+№\s*[^\s]+\s+от\s+{DATE}\s+сроком до\s+{DATE}",
            "{{organization_name}} было внесено предписание об устранении нарушений "
            "№ {{prescription_number}} от {{prescription_date}} сроком до {{deadline_date}}",
        )
        add(
            19,
            r'просим\s+ТОО\s+(?:"[^"]+"|«[^»]+»)',
            "просим {{organization_name}}",
        )
        add(19, rf"Астана,\s*район\s+Нура,.*?(?=\s+\d{{1,2}}\s+{MONTH})", "{{address}}")
        add(
            19,
            rf"\d{{1,2}}\s+{MONTH}(?:\s+\d{{4}}\s+года?)?\s+в\s+\d{{1,2}}:\d{{2}}",
            "{{appointment_date}} в {{appointment_time}}",
        )

        if not texts[25].startswith("Главный специалист Департамента"):
            raise ValueError("Expected specialist signature was not found")
        specialist_name = "М. Әметова"
        name_start = texts[25].find(specialist_name)
        if name_start < 0:
            specialist_name = "Д.К. Жалелова"
            name_start = texts[25].find(specialist_name)
        if name_start < 0:
            raise ValueError("Expected specialist name was not found")
        edits[25] = [
            (name_start, name_start + len(specialist_name), "{{specialist_name}}")
        ]

        for index, replacements in edits.items():
            replace_matches(paragraphs[index], replacements)

        result = "\n".join(
            "".join(text_of(node) for node in paragraph)
            for paragraph in paragraph_nodes(doc)
        )
        if set(TOKEN.findall(result)) != PRESCRIPTION_SLOTS:
            raise ValueError("Adapted template is missing a required API field")

        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "w") as adapted:
            for info in archive.infolist():
                if info.filename == "word/document.xml":
                    data = doc.toxml(encoding="UTF-8")
                elif info.filename == "docProps/core.xml":
                    # Do not carry source author, company, subject or document title
                    # metadata into generated notices.
                    props = parse_xml(archive.read(info.filename))
                    for name in (
                        "creator",
                        "lastModifiedBy",
                        "title",
                        "subject",
                        "description",
                        "keywords",
                    ):
                        nodes = [
                            node
                            for node in props.getElementsByTagName("*")
                            if node.localName == name
                        ]
                        for node in nodes:
                            if node.parentNode is not None:
                                node.parentNode.removeChild(node)
                    data = props.toxml(encoding="UTF-8")
                else:
                    data = archive.read(info.filename)
                adapted.writestr(info, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    prepare(arguments.source, arguments.output)
