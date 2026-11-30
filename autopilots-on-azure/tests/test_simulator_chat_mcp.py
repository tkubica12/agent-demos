import asyncio
import json
import os
import unittest
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

import httpx

from autopilots_identity import simulator_chat_mcp
from autopilots_identity.simulator_chat_mcp import (
    SimulatorChatError,
    find_people,
    read_messages,
    send_message,
)


class SimulatorChatMcpTests(unittest.TestCase):
    @contextmanager
    def connector(self, responses):
        original_client = httpx.AsyncClient
        seen = []

        def handle(request):
            seen.append(request)
            status, body = responses.pop(0)
            return httpx.Response(status, json=body)

        with (
            patch.dict(os.environ, {
                "SIMULATOR_SERVICE_URL": "https://simulator.example",
                "SIMULATOR_CHANNEL_CLIENT_ID": "channel-app",
            }),
            patch.object(simulator_chat_mcp, "connector_token", AsyncMock(return_value="agent-token")),
            patch.object(
                simulator_chat_mcp.httpx,
                "AsyncClient",
                side_effect=lambda **kwargs: original_client(transport=httpx.MockTransport(handle), **kwargs),
            ),
        ):
            yield seen

    def test_send_message_targets_person_group_chat_and_thread(self):
        with self.connector([
            (201, {"id": "personal-chat", "activityId": "m-1"}),
            (201, {"id": "group-chat", "activityId": "m-2"}),
            (201, {"id": "m-3"}),
            (201, {"id": "m-4"}),
            (201, {"id": "m-5"}),
        ]) as seen:
            person = asyncio.run(send_message("Hello Eva", person_id="user-eva"))
            group = asyncio.run(send_message(
                "Kickoff", member_ids=["user-eva", "user-jan"], topic="Outage review",
            ))
            chat = asyncio.run(send_message("Update", conversation_id="group-chat"))
            thread = asyncio.run(send_message("Reply", conversation_id="group-chat", reply_chain_id="root-1"))
            legacy = asyncio.run(send_message("Reply", conversation_id="group-chat;messageid=root-1"))

        bodies = [json.loads(request.content) for request in seen]
        self.assertEqual([request.url.path for request in seen], [
            "/v3/conversations",
            "/v3/conversations",
            "/v3/conversations/group-chat/activities",
            "/v3/conversations/group-chat/replyChains/root-1",
            "/v3/conversations/group-chat/replyChains/root-1",
        ])
        self.assertTrue(all(request.headers["Authorization"] == "Bearer agent-token" for request in seen))
        self.assertEqual(bodies[0], {
            "members": [{"id": "user-eva"}], "isGroup": False,
            "activity": {"type": "message", "text": "Hello Eva", "textFormat": "markdown"},
        })
        self.assertEqual(bodies[1]["members"], [{"id": "user-eva"}, {"id": "user-jan"}])
        self.assertEqual((bodies[1]["isGroup"], bodies[1]["topicName"]), (True, "Outage review"))
        self.assertEqual(person, {"conversationId": "personal-chat", "activityId": "m-1", "replyChainId": ""})
        self.assertEqual(group["conversationId"], "group-chat")
        self.assertEqual(chat, {"conversationId": "group-chat", "activityId": "m-3", "replyChainId": ""})
        self.assertEqual(thread, {"conversationId": "group-chat", "activityId": "m-4", "replyChainId": "root-1"})
        self.assertEqual(legacy["replyChainId"], "root-1")

    def test_invalid_targets_fail_before_calling_the_simulator(self):
        invalid = (
            ({"person_id": "user-eva", "conversation_id": "chat"}, "exactly one target"),
            ({}, "exactly one target"),
            ({"member_ids": ["user-eva"]}, "topic"),
            ({"person_id": "user-eva", "reply_chain_id": "root-1"}, "requires conversation_id"),
            ({"conversation_id": "chat;messageid=root-1", "reply_chain_id": "root-2"}, "does not match"),
        )
        with self.connector([]) as seen:
            for arguments, message in invalid:
                with self.subTest(arguments=arguments), self.assertRaisesRegex(SimulatorChatError, message):
                    asyncio.run(send_message("Hello", **arguments))
            with self.assertRaisesRegex(SimulatorChatError, "text is required"):
                asyncio.run(send_message("  ", person_id="user-eva"))
        self.assertEqual(seen, [])

    def test_reads_threads_and_reports_simulator_errors(self):
        message = {
            "id": "reply-1", "replyChainId": "root-1", "replyToId": "root-1",
            "from": {"id": "user-eva", "name": "Eva", "aadObjectId": None, "role": "user"},
            "text": "x" * 5000, "timestamp": "2025-01-01T00:00:00Z", "attachments": [],
        }
        with self.connector([
            (200, {"value": [message]}),
            (200, {"value": [{"id": "user-eva", "name": "Eva", "aadObjectId": None, "email": "eva@example"}]}),
            (403, {"error": {"code": "BotNotInConversationRoster", "message": "The bot is not part of the roster."}}),
        ]) as seen:
            thread = asyncio.run(read_messages("group-chat;messageid=root-1", top=5))
            people = asyncio.run(find_people("eva"))
            with self.assertRaisesRegex(SimulatorChatError, "HTTP 403: BotNotInConversationRoster"):
                asyncio.run(read_messages("other-chat"))

        self.assertEqual(seen[0].url.path, "/v3/conversations/group-chat/messages")
        self.assertEqual(dict(seen[0].url.params), {"top": "5", "replyChainId": "root-1"})
        self.assertEqual(dict(seen[1].url.params), {"search": "eva", "top": "10"})
        self.assertEqual(thread["replyChainId"], "root-1")
        self.assertEqual(len(thread["messages"][0]["text"]), simulator_chat_mcp.MAX_LISTED_MESSAGE_CHARACTERS + 1)
        self.assertEqual(people["people"][0]["id"], "user-eva")


if __name__ == "__main__":
    unittest.main()
