from __future__ import annotations

import os
from functools import cache
from typing import Any
from urllib.parse import quote

import httpx
from mcp.server.fastmcp import FastMCP

from .tokens import AgentIdentityTokenProvider


THREAD_MARKER = ";messageid="
MAX_MESSAGE_CHARACTERS = 28000
MAX_LISTED_MESSAGE_CHARACTERS = 4000
MAX_TOPIC_CHARACTERS = 200
REQUEST_TIMEOUT_SECONDS = 30


class SimulatorChatError(RuntimeError):
    """The Agent Chat Simulator rejected a connector request or the tool input was invalid."""


@cache
def token_provider() -> AgentIdentityTokenProvider:
    return AgentIdentityTokenProvider.from_environment()


def required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SimulatorChatError(f"{name} is required for simulator chat tools.")
    return value


async def connector_token() -> str:
    client_id = required_setting("SIMULATOR_CHANNEL_CLIENT_ID")
    return await token_provider().get_agent_token(f"{client_id}/.default")


def path_segment(value: str) -> str:
    return quote(value, safe="")


def error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:500] or response.reason_phrase
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        error = body["error"]
        return f"{error.get('code') or 'Error'}: {error.get('message') or ''}".strip()
    detail = body.get("detail") if isinstance(body, dict) else body
    if isinstance(detail, dict) and detail.get("code") == "initial_activity_failed":
        return (
            f"chat {detail.get('resourceId')} was created, but its first message failed: "
            f"{detail.get('reason')}"
        )
    return str(detail)[:500]


async def connector_request(
    method: str,
    path: str,
    *,
    params: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    base_url = required_setting("SIMULATOR_SERVICE_URL").rstrip("/") + "/"
    token = await connector_token()
    async with httpx.AsyncClient(base_url=base_url, timeout=REQUEST_TIMEOUT_SECONDS) as client:
        response = await client.request(
            method,
            path,
            params=params,
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
    if response.is_error:
        raise SimulatorChatError(
            f"Simulator chat request failed with HTTP {response.status_code}: {error_detail(response)}"
        )
    return response.json()


def bounded(value: int, minimum: int, maximum: int, name: str) -> int:
    if not minimum <= value <= maximum:
        raise SimulatorChatError(f"{name} must be between {minimum} and {maximum}.")
    return value


def split_conversation(conversation_id: str, reply_chain_id: str = "") -> tuple[str, str]:
    chat_id, marker, legacy_root = conversation_id.strip().partition(THREAD_MARKER)
    root = reply_chain_id.strip()
    if marker and root and root != legacy_root:
        raise SimulatorChatError("reply_chain_id does not match the thread in conversation_id.")
    if not chat_id:
        raise SimulatorChatError("conversation_id is required.")
    return chat_id, root or legacy_root


def message_activity(text: str) -> dict[str, str]:
    if not text.strip():
        raise SimulatorChatError("text is required.")
    if len(text) > MAX_MESSAGE_CHARACTERS:
        raise SimulatorChatError(f"text exceeds the {MAX_MESSAGE_CHARACTERS} character chat message limit.")
    return {"type": "message", "text": text, "textFormat": "markdown"}


def listed_message(item: dict[str, Any]) -> dict[str, Any]:
    text = str(item.get("text") or "")
    if len(text) > MAX_LISTED_MESSAGE_CHARACTERS:
        text = text[:MAX_LISTED_MESSAGE_CHARACTERS] + "…"
    sender = item.get("from") or {}
    return {
        "id": item.get("id"),
        "replyChainId": item.get("replyChainId"),
        "replyToId": item.get("replyToId"),
        "from": {"id": sender.get("id"), "name": sender.get("name"), "role": sender.get("role")},
        "text": text,
        "timestamp": item.get("timestamp"),
        "attachments": item.get("attachments") or [],
        **({"replyCount": item["replyCount"]} if "replyCount" in item else {}),
    }


mcp = FastMCP(
    "Agent Identity simulator chat",
    host="127.0.0.1",
    port=int(os.getenv("SIMULATOR_CHAT_MCP_PORT", "18083")),
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
)


@mcp.tool()
async def find_people(query: str = "", top: int = 10) -> dict[str, Any]:
    """Search people in the chat directory by display name or email. Returns person ids for send_message."""
    payload = await connector_request(
        "GET",
        "v3/directory/users",
        params={"search": query.strip(), "top": str(bounded(top, 1, 50, "top"))},
    )
    return {"people": payload["value"]}


@mcp.tool()
async def list_chats(top: int = 50) -> dict[str, Any]:
    """List chats and channels this agent belongs to, most recently active first."""
    payload = await connector_request("GET", "v3/conversations")
    chats = payload["conversations"][: bounded(top, 1, 200, "top")]
    return {
        "chats": [
            {
                "conversationId": chat.get("id"),
                "type": chat.get("conversationType"),
                "topic": chat.get("topicName"),
                "members": [
                    {"id": member.get("id"), "name": member.get("name")}
                    for member in chat.get("members") or []
                ],
                "lastMessageAt": chat.get("lastMessageAt"),
            }
            for chat in chats
        ]
    }


@mcp.tool()
async def read_messages(conversation_id: str, reply_chain_id: str = "", top: int = 30) -> dict[str, Any]:
    """Read recent top-level messages of a chat, or one thread (root and latest replies) when reply_chain_id is set."""
    chat_id, root = split_conversation(conversation_id, reply_chain_id)
    params = {"top": str(bounded(top, 1, 100, "top"))}
    if root:
        params["replyChainId"] = root
    payload = await connector_request(
        "GET",
        f"v3/conversations/{path_segment(chat_id)}/messages",
        params=params,
    )
    return {
        "conversationId": chat_id,
        "replyChainId": root,
        "messages": [listed_message(item) for item in payload["value"]],
    }


@mcp.tool()
async def send_message(
    text: str,
    person_id: str = "",
    conversation_id: str = "",
    member_ids: list[str] | None = None,
    topic: str = "",
    reply_chain_id: str = "",
) -> dict[str, Any]:
    """Send a Markdown chat message as this agent. Choose exactly one target:
    person_id opens or reuses the 1:1 chat with that person; conversation_id posts into an existing chat,
    or into its thread when reply_chain_id is set (or the id contains ;messageid=); member_ids with topic
    creates a new group chat. Replies from people arrive later as normal chat messages."""
    activity = message_activity(text)
    members = [member.strip() for member in member_ids or [] if member.strip()]
    targets = [bool(person_id.strip()), bool(conversation_id.strip()), bool(members)]
    if sum(targets) != 1:
        raise SimulatorChatError("Choose exactly one target: person_id, conversation_id or member_ids.")
    if reply_chain_id.strip() and not conversation_id.strip():
        raise SimulatorChatError("reply_chain_id requires conversation_id.")
    if person_id.strip():
        payload = await connector_request(
            "POST",
            "v3/conversations",
            body={"members": [{"id": person_id.strip()}], "isGroup": False, "activity": activity},
        )
        return {"conversationId": payload["id"], "activityId": payload.get("activityId"), "replyChainId": ""}
    if members:
        if not 1 <= len(topic.strip()) <= MAX_TOPIC_CHARACTERS:
            raise SimulatorChatError(f"A group chat needs a topic of 1 to {MAX_TOPIC_CHARACTERS} characters.")
        payload = await connector_request(
            "POST",
            "v3/conversations",
            body={
                "members": [{"id": member} for member in members],
                "isGroup": True,
                "topicName": topic.strip(),
                "activity": activity,
            },
        )
        return {"conversationId": payload["id"], "activityId": payload.get("activityId"), "replyChainId": ""}
    chat_id, root = split_conversation(conversation_id, reply_chain_id)
    path = (
        f"v3/conversations/{path_segment(chat_id)}/replyChains/{path_segment(root)}"
        if root
        else f"v3/conversations/{path_segment(chat_id)}/activities"
    )
    payload = await connector_request("POST", path, body=activity)
    return {"conversationId": chat_id, "activityId": payload.get("id"), "replyChainId": root}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
