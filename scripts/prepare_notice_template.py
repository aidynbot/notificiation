"""One-time adaptation of the supplied article 8-1 reference; source stays intact.

Run from the repo root: python -m scripts.prepare_notice_template source.docx out.docx
This helper is specific to the supplied reference, not an upload endpoint.
"""

import argparse
import re
from pathlib import Path
from zipfile import ZipFile

from src.infrastructure.notifications.docx import (
    paragraph_nodes,
    parse_xml,
    replace_matches,
    text_of,
)


def prepare(source: Path, output: Path) -> None:
    if source.resolve() == output.resolve():
        raise ValueError("Keep the original reference unchanged")
    replacements = {
        "{Наименование организации(например ТОО «Айдын», или ИП Айдын)}": "{{organization_name}}",
        "БИН(Если ИП то будет ИИН): {12цифр}": "ИИН/БИН: {{identifier}}",
        "М. Әметова": "{{specialist_name}}",
        "обращений и поступивших материалов от ФИО": "обращений и поступивших материалов от {{full_name}}",
        "22 сентября  2026 года в 15:00": "{{appointment_date}} в {{appointment_time}}",
    }
    pattern = re.compile("|".join(re.escape(key) for key in replacements))
    with ZipFile(source) as archive:
        doc = parse_xml(archive.read("word/document.xml"))
        found: list[str] = []
        for nodes in paragraph_nodes(doc):
            text = "".join(text_of(node) for node in nodes)
            matches = list(pattern.finditer(text))
            found.extend(match.group() for match in matches)
            replace_matches(
                nodes,
                [
                    (match.start(), match.end(), replacements[match.group()])
                    for match in matches
                ],
            )
        if sorted(found) != sorted(replacements):
            raise ValueError("Reference does not match the expected editable slots")
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "w") as target:
            for info in archive.infolist():
                data = (
                    doc.toxml(encoding="UTF-8")
                    if info.filename == "word/document.xml"
                    else archive.read(info.filename)
                )
                target.writestr(info, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.output)
