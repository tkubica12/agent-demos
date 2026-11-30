from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import time
import uuid
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from microsoft_agents.activity import Activity, Attachment


INTERACTION_START = "<ADAPTIVE_CARD_REQUEST>"
INTERACTION_END = "</ADAPTIVE_CARD_REQUEST>"
ACTION_TOKEN_FIELD = "interactionActionToken"
ACTION_CHOICE_FIELD = "interactionChoice"
CARD_CONTENT_TYPE = "application/vnd.microsoft.card.adaptive"
MAX_REQUEST_BYTES = 262_144
MAX_CARD_MESSAGE_BYTES = 26_000
SHORTENED_NOTE = "Some content was shortened to fit the Teams card limits."
ELLIPSIS = "\u2026"
LIMITS = {
    "title": 120,
    "summary": 2_000,
    "sections": 8,
    "section heading": 100,
    "section text": 2_000,
    "facts": 20,
    "fact label": 60,
    "fact value": 400,
    "status label": 160,
    "table columns": 6,
    "table column": 60,
    "table rows": 25,
    "table cell": 300,
    "choices": 6,
    "choice label": 60,
}
IDENTIFIER_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
LOCALE_PATTERN = re.compile(
    r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"
)


def _shorten(text: str, maximum: int) -> str:
    if len(text) <= maximum:
        return text
    return text[: maximum - 1].rstrip() + ELLIPSIS


def _bounded_text(
    value: object,
    *,
    field: str,
    shortened: list[str],
    required: bool = False,
) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise ValueError(f"{field} is required.")
    maximum = LIMITS[field]
    if len(text) > maximum:
        shortened.append(field)
        return _shorten(text, maximum)
    return text


def _bounded_list(
    value: object,
    *,
    field: str,
    shortened: list[str],
) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array.")
    maximum = LIMITS[field]
    if len(value) > maximum:
        shortened.append(field)
        return value[:maximum]
    return value


def validate_interaction_spec(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Adaptive Card request must be an object.")
    kind = str(value.get("kind") or "").strip().lower()
    if kind not in {"display", "choice", "confirm"}:
        raise ValueError("kind must be display, choice, or confirm.")
    shortened: list[str] = []
    locale = str(value.get("locale") or "en-US").strip()
    spec: dict[str, Any] = {
        "kind": kind,
        "title": _bounded_text(
            value.get("title"),
            field="title",
            shortened=shortened,
            required=True,
        ),
        "summary": _bounded_text(
            value.get("summary"),
            field="summary",
            shortened=shortened,
        ),
        "locale": locale if len(locale) <= 20 and LOCALE_PATTERN.fullmatch(locale) else "en-US",
        "sections": [],
        "facts": [],
        "table": None,
        "status": None,
        "choices": [],
    }
    for section in _bounded_list(
        value.get("sections"),
        field="sections",
        shortened=shortened,
    ):
        if not isinstance(section, dict):
            raise ValueError("Each section must be an object.")
        spec["sections"].append(
            {
                "heading": _bounded_text(
                    section.get("heading"),
                    field="section heading",
                    shortened=shortened,
                ),
                "text": _bounded_text(
                    section.get("text"),
                    field="section text",
                    shortened=shortened,
                    required=True,
                ),
            }
        )
    for fact in _bounded_list(
        value.get("facts"),
        field="facts",
        shortened=shortened,
    ):
        if not isinstance(fact, dict):
            raise ValueError("Each fact must be an object.")
        spec["facts"].append(
            {
                "label": _bounded_text(
                    fact.get("label"),
                    field="fact label",
                    shortened=shortened,
                    required=True,
                ),
                "value": _bounded_text(
                    fact.get("value"),
                    field="fact value",
                    shortened=shortened,
                    required=True,
                ),
            }
        )
    status = value.get("status")
    if status is not None:
        if not isinstance(status, dict):
            raise ValueError("status must be an object.")
        tone = str(status.get("tone") or "neutral").strip().lower()
        spec["status"] = {
            "label": _bounded_text(
                status.get("label"),
                field="status label",
                shortened=shortened,
                required=True,
            ),
            "tone": tone if tone in {"neutral", "good", "warning", "attention"} else "neutral",
        }
    table = value.get("table")
    if table is not None:
        if not isinstance(table, dict):
            raise ValueError("table must be an object.")
        columns = [
            _bounded_text(
                item,
                field="table column",
                shortened=shortened,
                required=True,
            )
            for item in _bounded_list(
                table.get("columns"),
                field="table columns",
                shortened=shortened,
            )
        ]
        if not columns:
            raise ValueError("table columns are required.")
        rows = []
        for row in _bounded_list(
            table.get("rows"),
            field="table rows",
            shortened=shortened,
        ):
            if not isinstance(row, list):
                raise ValueError("Each table row must be an array.")
            if len(row) > len(columns):
                shortened.append("table row")
            cells = [*row[: len(columns)], *([""] * (len(columns) - len(row)))]
            rows.append(
                [
                    _bounded_text(
                        cell,
                        field="table cell",
                        shortened=shortened,
                    )
                    for cell in cells
                ]
            )
        spec["table"] = {"columns": columns, "rows": rows}
    for choice in _bounded_list(
        value.get("choices"),
        field="choices",
        shortened=shortened,
    ):
        if not isinstance(choice, dict):
            raise ValueError("Each choice must be an object.")
        identifier = str(choice.get("id") or "").strip().lower()
        if not IDENTIFIER_PATTERN.fullmatch(identifier):
            raise ValueError("Choice id is invalid.")
        spec["choices"].append(
            {
                "id": identifier,
                "label": _bounded_text(
                    choice.get("label"),
                    field="choice label",
                    shortened=shortened,
                    required=True,
                ),
            }
        )
    if kind == "confirm" and spec["choices"]:
        raise ValueError(
            "Confirm cards use bridge-owned Confirm and Cancel choices."
        )
    if kind == "confirm":
        spec["choices"] = [
            {
                "id": "confirm",
                "label": "Confirm",
            },
            {
                "id": "cancel",
                "label": "Cancel",
            },
        ]
    if kind in {"choice", "confirm"} and len(spec["choices"]) < 2:
        raise ValueError("Interactive cards require at least two choices.")
    if kind == "display" and spec["choices"]:
        raise ValueError("Display cards cannot contain choices.")
    if len({choice["id"] for choice in spec["choices"]}) != len(spec["choices"]):
        raise ValueError("Choice ids must be unique.")
    spec["shortened"] = bool(shortened)
    return spec


def _plain(value: object) -> str:
    if isinstance(value, (dict, list)):
        return ""
    return str(value or "").strip()


def interaction_text(value: object) -> str:
    if not isinstance(value, dict):
        return ""
    lines: list[str] = []
    if title := _plain(value.get("title")):
        lines.append(f"**{title}**")
    if summary := _plain(value.get("summary")):
        lines.append(summary)
    status = value.get("status")
    if isinstance(status, dict) and (label := _plain(status.get("label"))):
        lines.append(f"Status: {label}")
    for section in value.get("sections") or []:
        if not isinstance(section, dict):
            continue
        if heading := _plain(section.get("heading")):
            lines.append(f"**{heading}**")
        if text := _plain(section.get("text")):
            lines.append(text)
    for fact in value.get("facts") or []:
        if isinstance(fact, dict):
            lines.append(f"- {_plain(fact.get('label'))}: {_plain(fact.get('value'))}")
    table = value.get("table")
    if isinstance(table, dict):
        columns = table.get("columns") if isinstance(table.get("columns"), list) else []
        if columns:
            lines.append(" | ".join(_plain(item) for item in columns))
        for row in table.get("rows") or []:
            if isinstance(row, list):
                lines.append(" | ".join(_plain(item) for item in row))
    labels = [
        _plain(choice.get("label"))
        for choice in value.get("choices") or []
        if isinstance(choice, dict) and _plain(choice.get("label"))
    ]
    if labels:
        lines.append("Reply with one of: " + "; ".join(labels) + ".")
    return "\n\n".join(line for line in lines if line.strip())


def _join_text(*parts: str) -> str:
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def _block_text(raw: str) -> str:
    try:
        return interaction_text(json.loads(raw))
    except json.JSONDecodeError:
        return ""


def extract_interaction_request(
    response: str,
    *,
    issues: list[str] | None = None,
) -> tuple[str, dict[str, Any] | None]:
    issues = issues if issues is not None else []
    starts = response.count(INTERACTION_START)
    ends = response.count(INTERACTION_END)
    if starts == 0 and ends == 0:
        return response, None
    if starts != 1 or ends != 1:
        issues.append("Adaptive Card request markers are unbalanced or repeated.")
        visible = re.sub(
            re.escape(INTERACTION_START)
            + r"(.*?)"
            + re.escape(INTERACTION_END),
            lambda match: "\n\n" + _block_text(match.group(1)) + "\n\n",
            response,
            flags=re.DOTALL,
        )
        if INTERACTION_START in visible:
            visible = visible.split(INTERACTION_START, 1)[0]
        visible = visible.replace(INTERACTION_END, "")
        return re.sub(r"\n{3,}", "\n\n", visible).strip(), None
    start = response.index(INTERACTION_START)
    end = response.index(INTERACTION_END, start)
    raw = response[start + len(INTERACTION_START) : end].strip()
    visible = (
        response[:start] + response[end + len(INTERACTION_END) :]
    ).strip()
    if len(raw.encode("utf-8")) > MAX_REQUEST_BYTES:
        issues.append("Adaptive Card request is too large.")
        return _join_text(visible, "(A card was omitted because it was too large to display.)"), None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        issues.append("Adaptive Card request is invalid JSON.")
        return _join_text(visible, raw), None
    try:
        return visible, validate_interaction_spec(payload)
    except ValueError as exc:
        issues.append(str(exc))
        return _join_text(visible, interaction_text(payload)), None


def _cipher(secret: str | None = None) -> Fernet:
    value = (
        secret
        or os.getenv("API_SERVER_KEY", "")
    )
    if not value:
        raise RuntimeError(
            "Adaptive Card action tokens require API_SERVER_KEY."
        )
    key = base64.urlsafe_b64encode(
        hashlib.sha256(value.encode("utf-8")).digest()
    )
    return Fernet(key)


def create_interaction_token(
    *,
    interaction_id: str,
    choice: dict[str, str],
    session_key: str,
    user_id: str,
    conversation_id: str,
    expires_at_unix: float,
    secret: str | None = None,
) -> str:
    payload = {
        "version": "1.0",
        "interactionId": interaction_id,
        "choiceId": choice["id"],
        "choiceMessage": f"I selected: {choice['label']}.",
        "sessionKey": session_key,
        "userId": user_id,
        "conversationId": conversation_id,
        "workerId": os.getenv("WORKER_ID", ""),
        "expiresAtUnix": expires_at_unix,
    }
    return _cipher(secret).encrypt(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).decode("ascii")


def decode_interaction_token(
    token: str,
    *,
    user_id: str,
    conversation_id: str,
    secret: str | None = None,
) -> dict[str, Any]:
    try:
        payload = json.loads(
            _cipher(secret).decrypt(token.encode("ascii"))
        )
    except (InvalidToken, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(
            "The Adaptive Card action token is invalid."
        ) from exc
    if not isinstance(payload, dict) or payload.get("version") != "1.0":
        raise ValueError("The Adaptive Card action token is invalid.")
    if float(payload.get("expiresAtUnix") or 0) <= time.time():
        raise ValueError("The Adaptive Card action has expired.")
    if payload.get("userId") != user_id:
        raise ValueError(
            "The Adaptive Card action belongs to another user."
        )
    if payload.get("conversationId") != conversation_id:
        raise ValueError(
            "The Adaptive Card action belongs to another conversation."
        )
    if payload.get("workerId") not in {
        "",
        os.getenv("WORKER_ID", ""),
    }:
        raise ValueError(
            "The Adaptive Card action belongs to another Worker."
        )
    return payload


def interaction_action_data(value: object) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    action = value.get("action")
    if isinstance(action, dict) and isinstance(action.get("data"), dict):
        value = action["data"]
    token = value.get(ACTION_TOKEN_FIELD)
    choice = value.get(ACTION_CHOICE_FIELD)
    if not isinstance(token, str) or not isinstance(choice, str):
        return None
    return {"token": token, "choice": choice}


def _text_block(
    text: str,
    *,
    weight: str | None = None,
    size: str | None = None,
    color: str | None = None,
) -> dict[str, Any]:
    block: dict[str, Any] = {
        "type": "TextBlock",
        "text": text,
        "wrap": True,
    }
    if weight:
        block["weight"] = weight
    if size:
        block["size"] = size
    if color:
        block["color"] = color
    return block


def _card_body(spec: dict[str, Any]) -> list[dict[str, Any]]:
    body = [
        _text_block(
            spec["title"],
            weight="Bolder",
            size="Medium",
        )
    ]
    if spec["summary"]:
        body.append(_text_block(spec["summary"]))
    if spec["status"]:
        color = {
            "neutral": "Default",
            "good": "Good",
            "warning": "Warning",
            "attention": "Attention",
        }[spec["status"]["tone"]]
        body.append(
            _text_block(
                spec["status"]["label"],
                weight="Bolder",
                color=color,
            )
        )
    for section in spec["sections"]:
        if section["heading"]:
            body.append(
                _text_block(section["heading"], weight="Bolder")
            )
        body.append(_text_block(section["text"]))
    if spec["facts"]:
        body.append(
            {
                "type": "FactSet",
                "facts": [
                    {
                        "title": fact["label"],
                        "value": fact["value"],
                    }
                    for fact in spec["facts"]
                ],
            }
        )
    if spec["table"]:
        columns = spec["table"]["columns"]
        body.append(
            {
                "type": "ColumnSet",
                "columns": [
                    {
                        "type": "Column",
                        "width": "stretch",
                        "items": [
                            _text_block(column, weight="Bolder")
                        ],
                    }
                    for column in columns
                ],
            }
        )
        for row in spec["table"]["rows"]:
            body.append(
                {
                    "type": "ColumnSet",
                    "columns": [
                        {
                            "type": "Column",
                            "width": "stretch",
                            "items": [_text_block(cell)],
                        }
                        for cell in row
                    ],
                    "separator": True,
                }
            )
    if spec.get("shortened"):
        note = _text_block(SHORTENED_NOTE, size="Small")
        note["isSubtle"] = True
        note["spacing"] = "Medium"
        body.append(note)
    return body


def _reduce_spec(spec: dict[str, Any]) -> bool:
    table = spec["table"]
    if table and len(table["rows"]) > 1:
        table["rows"].pop()
        return True
    if len(spec["facts"]) > 1:
        spec["facts"].pop()
        return True
    if len(spec["sections"]) > 1:
        spec["sections"].pop()
        return True
    texts: list[tuple[int, Any, Any]] = [
        (len(spec["summary"]), spec, "summary"),
        *((len(item["text"]), item, "text") for item in spec["sections"]),
        *((len(item["value"]), item, "value") for item in spec["facts"]),
        *(
            (len(cell), row, index)
            for row in (table["rows"] if table else [])
            for index, cell in enumerate(row)
        ),
    ]
    length, container, key = max(texts, key=lambda item: item[0], default=(0, None, None))
    if length > 120:
        container[key] = _shorten(container[key], length // 2)
        return True
    if table:
        spec["table"] = None
        return True
    if spec["facts"]:
        spec["facts"] = []
        return True
    if spec["sections"]:
        spec["sections"] = []
        return True
    if spec["summary"]:
        spec["summary"] = ""
        return True
    return False


def render_card(
    spec: dict[str, Any],
    *,
    session_key: str,
    user_id: str,
    conversation_id: str,
    expires_at_unix: float | None = None,
    text: str | None = None,
) -> tuple[Activity, str]:
    interaction_id = uuid.uuid4().hex
    spec = copy.deepcopy(spec)
    actions: list[dict[str, Any]] = []
    if spec["choices"]:
        expiry = expires_at_unix or (time.time() + 15 * 60)
        for choice in spec["choices"]:
            token = create_interaction_token(
                interaction_id=interaction_id,
                choice=choice,
                session_key=session_key,
                user_id=user_id,
                conversation_id=conversation_id,
                expires_at_unix=expiry,
            )
            data = {
                ACTION_TOKEN_FIELD: token,
                ACTION_CHOICE_FIELD: choice["id"],
            }
            actions.append(
                {
                    "type": "Action.Execute",
                    "title": choice["label"],
                    "verb": "autopilot.interaction.choice",
                    "data": data,
                    "fallback": {
                        "type": "Action.Submit",
                        "title": choice["label"],
                        "data": data,
                    },
                }
            )
    activity_text = text or spec["summary"] or spec["title"]
    budget = MAX_CARD_MESSAGE_BYTES - len(activity_text.encode("utf-8"))
    while True:
        card: dict[str, Any] = {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard",
            "version": "1.4",
            "lang": spec["locale"],
            "body": _card_body(spec),
        }
        if actions:
            card["actions"] = actions
        if len(json.dumps(card, ensure_ascii=False).encode("utf-8")) <= budget:
            break
        if not _reduce_spec(spec):
            raise ValueError("Adaptive Card exceeds the Teams message size limit.")
        spec["shortened"] = True
    activity = Activity(
        type="message",
        text=activity_text,
        attachments=[
            Attachment(
                contentType=CARD_CONTENT_TYPE,
                content=card,
            )
        ],
    )
    return activity, interaction_id


def completed_card(
    *,
    choice_label: str,
) -> dict[str, Any]:
    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            _text_block("Response received", weight="Bolder"),
            _text_block(choice_label, color="Good"),
        ],
    }
