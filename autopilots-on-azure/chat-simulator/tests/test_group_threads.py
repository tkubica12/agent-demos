"""Group-chat reply chains, image attachments and agent read endpoints over the synthetic connector fixture."""

import base64
from urllib.parse import urlparse

import pytest

from backend.channel import FILE_DOWNLOAD
from tests.test_agent_channel import AGENT_A, agents, app, client, installed  # noqa: F401


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def teams_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    return response.json()["error"]["message"]


@pytest.fixture
def group(client, accounts, agents):
    response = client.post("/api/chats", headers=accounts["owner"]["headers"], json={
        "name": "Operations", "memberIds": [accounts["member"]["user"]["id"], agents["A"]["userId"]],
    })
    assert response.status_code == 201
    return response.json()["conversationId"]


def post(client, headers, conversation, **body):
    response = client.post(f"/api/conversations/{conversation}/messages", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_group_chat_l1_and_l2_deliveries_use_teams_reply_chain_shapes_with_image_files(
    client, app, accounts, agents, group,
):
    owner, member = accounts["owner"]["headers"], accounts["member"]["headers"]
    delivered = app.state.protocol_fixture["activities"]
    root = post(client, owner, group, text="Root question")
    activity = delivered[-1]
    assert activity["conversation"]["id"] == group and activity["conversation"]["conversationType"] == "groupChat"
    assert "replyToId" not in activity
    assert activity["channelData"]["replyChain"] == {"id": root["id"]}
    assert activity["channelData"]["chat"] == {"id": group}

    upload = client.post(f"/api/conversations/{group}/files", headers=member,
                         files={"file": ("pasted-image-20260101-120000.png", PNG, "image/png")})
    assert upload.status_code == 201 and upload.json()["contentType"] == "image/png"
    reply = post(client, member, group, text="Screenshot", replyToId=root["id"], attachmentIds=[upload.json()["id"]])
    assert reply["threadId"] == root["id"] and reply["replyToId"] == root["id"]
    activity = delivered[-1]
    assert activity["conversation"]["id"] == f"{group};messageid={root['id']}"
    assert activity["conversation"]["conversationType"] == "groupChat" and activity["conversation"]["isGroup"] is True
    assert activity["replyToId"] == root["id"]
    assert activity["channelData"]["replyChain"] == {"id": root["id"]}
    assert activity["channelData"]["chat"] == {"id": group}
    [attachment] = activity["attachments"]
    assert attachment["contentType"] == FILE_DOWNLOAD
    assert attachment["name"] == "pasted-image-20260101-120000.png"
    assert attachment["content"]["contentType"] == "image/png" and attachment["content"]["fileType"] == "png"
    assert attachment["content"]["size"] == len(PNG)
    url = urlparse(attachment["content"]["downloadUrl"])
    download = client.get(f"{url.path}?{url.query}")
    assert download.content == PNG and download.headers["content-type"] == "image/png"

    nested = post(client, owner, group, text="Reply to a reply stays in the root chain", replyToId=reply["id"])
    assert nested["threadId"] == root["id"]
    assert delivered[-1]["conversation"]["id"] == f"{group};messageid={root['id']}"
    listed = client.get(f"/api/conversations/{group}/messages", headers=owner).json()
    assert [(m["text"], m["threadId"]) for m in listed][-3:] == [
        ("Root question", None), ("Screenshot", root["id"]), ("Reply to a reply stays in the root chain", root["id"]),
    ]


def test_agent_thread_routes_legacy_replies_and_teams_errors(client, app, accounts, agents, installed, group):
    headers = agents["A"]["headers"]
    owner = accounts["owner"]["headers"]
    root = post(client, owner, group, text="Thread me")
    legacy = client.post(f"/v3/conversations/{group}/activities/{root['id']}", headers=headers,
                         json={"type": "message", "text": "Plain reply"})
    assert legacy.status_code == 200
    plain = client.get(f"/api/messages/{legacy.json()['id']}", headers=owner).json()
    assert plain["threadId"] is None and plain["replyToId"] == root["id"]

    marker = client.post(f"/v3/conversations/{group};messageid={root['id']}/activities/{root['id']}",
                         headers=headers, json={"type": "message", "text": "Legacy thread form"})
    chain = client.post(f"/v3/conversations/{group}/replyChains/{root['id']}", headers=headers,
                        json={"type": "message", "text": "Reply chain form"})
    assert marker.status_code == 200 and chain.status_code == 200
    for response in (marker, chain):
        message = client.get(f"/api/messages/{response.json()['id']}", headers=owner).json()
        assert message["threadId"] == root["id"]
    updated = client.put(f"/v3/conversations/{group}/activities/{legacy.json()['id']}", headers=headers,
                         json={"type": "message", "text": "Edited plain reply"})
    assert updated.status_code == 200
    assert client.get(f"/api/messages/{legacy.json()['id']}", headers=owner).json()["threadId"] is None

    message = teams_error(client.post(f"/v3/conversations/{group};messageid={root['id']}/replyChains/{root['id']}",
                                      headers=headers, json={"type": "message", "text": "x"}), 400, "BadArgument")
    assert message == ("conversationId must be a thread id (19:...@...), not a reply-chain id (;messageid=) "
                       "or a user id; the reply chain is identified by replyChainId")
    teams_error(client.post(f"/v3/conversations/19:missing@thread.v2/replyChains/{root['id']}", headers=headers,
                            json={"type": "message", "text": "x"}), 404, "ConversationNotFound")
    for missing in ("00000000-0000-4000-8000-000000000000", marker.json()["id"], installed["message"]["id"]):
        message = teams_error(client.post(f"/v3/conversations/{group}/replyChains/{missing}", headers=headers,
                                          json={"type": "message", "text": "x"}), 404, "ActivityNotFoundInConversation")
        assert message == "Message does not exist in the thread."
    personal = client.post("/api/chats", headers=owner, json={"memberIds": [agents["A"]["userId"]]}).json()
    hello = post(client, owner, personal["conversationId"], text="Hello")
    for route in (f"/v3/conversations/{personal['conversationId']}/replyChains/{hello['id']}",
                  f"/v3/conversations/{personal['conversationId']};messageid={hello['id']}/activities"):
        message = teams_error(client.post(route, headers=headers, json={"type": "message", "text": "x"}),
                              400, "BadArgument")
        assert message == "Reply chains is not allowed in this thread type."
    assert client.post(f"/api/conversations/{personal['conversationId']}/messages", headers=owner,
                       json={"text": "No threads in 1:1", "replyToId": hello["id"]}).status_code == 422
    teams_error(client.post(f"/v3/conversations/{group}/replyChains/{root['id']}", headers=agents["B"]["headers"],
                            json={"type": "message", "text": "x"}), 403, "BotNotInConversationRoster")


def test_agent_directory_conversation_list_and_message_history(client, app, accounts, agents, installed, group):
    headers = agents["A"]["headers"]
    owner, member = accounts["owner"]["headers"], accounts["member"]["headers"]
    users = client.get("/v3/directory/users", headers=headers, params={"search": "SVOBOD"}).json()["value"]
    assert users == [{"id": accounts["member"]["user"]["id"], "name": "Jana Svobodová",
                      "aadObjectId": users[0]["aadObjectId"], "email": "jana.svobodova@simulator.test"}]
    assert users[0]["aadObjectId"]
    listed = client.get("/v3/directory/users", headers=headers, params={"top": 2}).json()["value"]
    assert [user["name"] for user in listed] == ["Alex Novák", "Jana Svobodová"]
    assert client.get("/v3/directory/users", headers=headers, params={"search": "Agent"}).json() == {"value": []}
    teams_error(client.get("/v3/directory/users", headers=headers, params={"top": 51}), 400, "BadArgument")

    root = post(client, owner, group, text="Root with **markdown** <at>Jana</at>")
    post(client, member, group, text="First reply", replyToId=root["id"])
    file = client.post(f"/api/conversations/{group}/files", headers=member,
                       files={"file": ("pasted-image-20260101-120001.png", PNG, "image/png")}).json()
    post(client, member, group, text="Image reply", replyToId=root["id"], attachmentIds=[file["id"]])
    latest = post(client, owner, group, text="Second top-level")

    conversations = client.get("/v3/conversations", headers=headers).json()
    assert conversations["continuationToken"] is None
    first = conversations["conversations"][0]
    assert first["id"] == group and first["conversationType"] == "groupChat" and first["isGroup"] is True
    assert first["topicName"] == "Operations" and first["lastMessageAt"] == latest["createdAt"]
    assert {m["id"] for m in first["members"]} == {
        f"28:{AGENT_A}", accounts["owner"]["user"]["id"], accounts["member"]["user"]["id"],
    }
    assert {c["id"] for c in conversations["conversations"]} == {group, installed["conversation"]}
    assert group not in {c["id"] for c in client.get("/v3/conversations", headers=agents["B"]["headers"]).json()[
        "conversations"]}

    top_level = client.get(f"/v3/conversations/{group}/messages", headers=headers).json()["value"]
    assert [m["text"] for m in top_level] == ["Root with **markdown** @Jana", "Second top-level"]
    assert top_level[0]["replyCount"] == 2 and top_level[0]["replyChainId"] == root["id"]
    assert top_level[0]["replyToId"] is None and top_level[0]["from"]["role"] == "user"
    assert client.get(f"/v3/conversations/{group}/messages", headers=headers,
                      params={"top": 1}).json()["value"][0]["id"] == latest["id"]
    thread = client.get(f"/v3/conversations/{group}/messages", headers=headers,
                        params={"replyChainId": root["id"], "top": 1}).json()["value"]
    assert [m["text"] for m in thread] == ["Root with **markdown** @Jana", "Image reply"]
    assert thread[1]["replyToId"] == root["id"] and "replyCount" not in thread[1]
    assert thread[1]["attachments"] == [{"name": "pasted-image-20260101-120001.png", "contentType": "image/png",
                                         "size": len(PNG)}]
    legacy = client.get(f"/v3/conversations/{group};messageid={root['id']}/messages", headers=headers).json()["value"]
    assert [m["text"] for m in legacy] == ["Root with **markdown** @Jana", "First reply", "Image reply"]
    teams_error(client.get(f"/v3/conversations/{group}/messages", headers=headers, params={"top": 101}),
                400, "BadArgument")
    teams_error(client.get(f"/v3/conversations/{group}/messages", headers=headers,
                           params={"replyChainId": thread[1]["id"]}), 404, "ActivityNotFoundInConversation")
    teams_error(client.get("/v3/conversations/missing/messages", headers=headers), 404, "ConversationNotFound")
    teams_error(client.get(f"/v3/conversations/{group}/messages", headers=agents["B"]["headers"]),
                403, "BotNotInConversationRoster")


def test_proactive_group_chat_accepts_bot_member_id_for_the_calling_agent(client, accounts, agents):
    headers = agents["A"]["headers"]
    users = client.get("/v3/directory/users", headers=headers, params={"search": "simulator.test"}).json()["value"]
    member_ids = [user["id"] for user in users if user["name"] in {"Alex Novák", "Jana Svobodová"}]
    response = client.post("/v3/conversations", headers=headers, json={
        "isGroup": True, "topicName": "Scheduled report",
        "members": [{"id": f"28:{AGENT_A}"}, *({"id": value} for value in member_ids)],
        "activity": {"type": "message", "text": "Daily status"},
    })
    assert response.status_code in {200, 201}, response.text
    conversation = response.json()["id"]
    history = client.get(f"/v3/conversations/{conversation}/messages", headers=headers).json()["value"]
    assert [(m["text"], m["from"]["role"]) for m in history] == [("Daily status", "bot")]


def test_health_reports_the_running_release(client, monkeypatch):
    monkeypatch.setenv("TSIM_RELEASE", "2026.01.01-abc123")
    assert client.get("/api/health").json() == {"status": "ok", "release": "2026.01.01-abc123"}
