"""Small shared validators used by request models."""

import re

EMAIL = re.compile(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+")


def email_address(value: str) -> str:
    value = value.strip()
    if not EMAIL.fullmatch(value):
        raise ValueError("Enter one valid email address.")
    return value


def single_line(value: str) -> str:
    value = value.strip()
    if not value or any(char in value for char in "\r\n\x00"):
        raise ValueError("Enter a non-empty single line.")
    return value
