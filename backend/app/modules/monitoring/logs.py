"""Lecture à la demande. Les lignes du journal ne sont pas enregistrées en base."""
import re
from datetime import datetime

from pydantic import BaseModel


class LogLine(BaseModel):
    at: datetime | None
    level: str
    message: str


class ContainerLogs(BaseModel):
    container_id: int
    fetched_at: datetime
    lines: list[LogLine]


_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_HTTP_QUERY = re.compile(r"(\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) /[^?\s]*)\?\S*(?= HTTP/)")
_SENSITIVE = re.compile(
    r"password|passwd|\bpwd\b|secret|api[-_ ]?key|authorization|\bbearer\b|cookie|token|"
    r"private[-_ ]?key|credential|session[-_ ]?id|://[^/\s]+@|\?[^\s]*=|"
    r"\beyJ[\w-]+\.[\w-]+\.|[A-Za-z0-9+/=_-]{48,}|\b(?:statement|parameters?):",
    re.IGNORECASE,
)
_LEVELS = (
    ("error", re.compile(r"\b(?:error|fatal|critical|panic|exception|traceback)\b|connection refused| HTTP/\S+\" 5\d\d", re.I)),
    ("warn", re.compile(r"\b(?:warn(?:ing)?|timeout|timed out)\b| HTTP/\S+\" 4\d\d", re.I)),
    ("debug", re.compile(r"\b(?:debug|trace)\b", re.I)),
    ("info", re.compile(r"\b(?:log|notice|info)\b", re.I)),
)


def safe_message(text: str) -> str:
    # Masquer toute la ligne, y compris les valeurs entre guillemets et les espaces.
    if len(text) > 4096:
        return "[Ligne trop longue masquée]"
    clean = _CONTROL.sub("", _ANSI.sub("", text)).strip()
    # Conserver la route et le code HTTP, sans les données de la requête.
    clean = _HTTP_QUERY.sub(r"\1?[masqué]", clean)
    if _SENSITIVE.search(clean):
        return "[Contenu sensible masqué]"
    return clean


def parse_tail(raw: str, limit: int) -> list[LogLine]:
    result = []
    for line in raw.rstrip("\n").split("\n")[-limit:]:
        if not line:
            continue
        stamp, _, text = line.partition(" ")
        try:
            at = datetime.fromisoformat(stamp)
        except ValueError:
            at, text = None, line
        message = safe_message(text)
        level = next((name for name, pattern in _LEVELS if pattern.search(message)), "other")
        result.append(LogLine(at=at, level=level, message=message))
    return result
