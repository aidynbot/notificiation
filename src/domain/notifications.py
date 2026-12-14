"""Notice data and deterministic Kazakhstan identifier validation."""

import re
from dataclasses import dataclass
from datetime import date, time
from typing import Literal


def valid_identifier(value: str) -> bool:
    """Check 12 ASCII digits and the two-pass IIN/BIN checksum.

    This does not establish that a person or organisation exists in a registry.
    """
    if not re.fullmatch(r"[0-9]{12}", value) or value == "000000000000":
        return False
    digits = [int(char) for char in value]
    check = sum(a * b for a, b in zip(digits[:11], range(1, 12))) % 11
    if check == 10:
        check = (
            sum(a * b for a, b in zip(digits[:11], (3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2)))
            % 11
        )
    return check < 10 and check == digits[11]


@dataclass(frozen=True)
class Notice:
    article: str
    organization_name: str
    identifier: str
    appointment_date: date
    appointment_time: time
    full_name: str
    specialist_name: Literal["М. Әметова", "Д.К. Жалелова"] = "М. Әметова"
    protocol_number: str | None = None


@dataclass(frozen=True)
class Prescription:
    article: str
    organization_name: str
    act_number: str
    inspection_act_date: date
    prescription_number: str
    prescription_date: date
    deadline_date: date
    address: str
    appointment_date: date
    appointment_time: time
    specialist_name: Literal["М. Әметова", "Д.К. Жалелова"]


@dataclass(frozen=True)
class Article:
    code: str
    title: str


class UnknownArticle(Exception):
    pass


class InvalidTemplate(Exception):
    pass
