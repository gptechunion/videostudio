"""Separate a pasted script's leading production notes from audience-facing copy."""
import re

from jsonschema.exceptions import ValidationError


_MARK = r"[ \t#*_]*"
_DURATION = (r"(?:продолжительность|длительность|хронометраж)(?:[ \t]+(?:ролика|видео))?"
             r"[ \t*_:—–-]+(?:около[ \t]+|примерно[ \t]+|[~≈][ \t]*)?"
             r"\d+(?:[.,:]\d+)?(?:[ \t]*[–—-][ \t]*\d+)?[ \t]*"
             r"(?:с|сек(?:унд(?:а|ы|у)?)?|мин(?:ут(?:а|ы|у)?)?)\b")
_TITLE = (r"сценарий(?:[ \t]+(?:ролика|видео))?[ \t*_:—–-]*"
          r'(?:«[^»\n]+»|“[^”\n]+”|„[^“\n]+“|"[^"\n]+")')
_HEADER = re.compile(
    _MARK + r"(?:" + _TITLE + r"(?=[.*_ \t]*(?:\n|$|" + _DURATION + r"))|"
    + _DURATION + r"(?=[*_ \t]*(?:[.\n]|$))|сценарий[ \t*_:]*(?=\n|$))"
    + r"[*_. \t]*", re.I)


def script_body(raw):
    """Only strip anchored, explicit metadata. Preserve the body, including line breaks."""
    text = raw.strip().lstrip("\ufeff").lstrip()
    while match := _HEADER.match(text):
        text = text[match.end():].lstrip()
    if not text:
        raise ValueError("Пустой сценарий. Добавьте текст после названия и длительности.")
    return text


def check_copy(*fields):
    for field in fields:
        if isinstance(field, str) and _HEADER.match(field.strip()):
            raise ValidationError("Убери служебную шапку сценария и хронометраж из текста на экране")
