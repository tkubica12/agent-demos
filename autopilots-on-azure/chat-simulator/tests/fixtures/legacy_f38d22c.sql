-- SQLite dump produced by the chat-simulator backend at commit f38d22c (pre group-thread schema and data shape).
-- Contains a channel thread, a group chat with agent replies addressed with replyToId (top-level), an agent PNG upload and a personal agent chat.
BEGIN TRANSACTION;
CREATE TABLE activity_revisions (
	sequence INTEGER NOT NULL, 
	message_id VARCHAR NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	activity JSON NOT NULL, 
	PRIMARY KEY (sequence), 
	FOREIGN KEY(message_id) REFERENCES messages (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id)
);
INSERT INTO "activity_revisions" VALUES(1,'a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','{"type": "message", "id": "a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "timestamp": "2026-11-30T14:12:14.730846Z", "from": {"id": "2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5", "name": "Alex Nov\u00e1k", "aadObjectId": "c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd"}, "conversation": {"conversationType": "channel", "id": "19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2", "name": "General", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Hello", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}, "team": {"id": "af5152d2-7326-43a6-9cdd-a8daed814256"}, "channel": {"id": "23830495-f73e-4a56-918f-a26bf0200523"}}, "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(2,'5a0517d1-3278-4d26-8798-ee5ef24b9591','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','{"type": "message", "id": "5a0517d1-3278-4d26-8798-ee5ef24b9591", "timestamp": "2026-11-30T14:12:14.845014Z", "from": {"id": "5b9c1978-3f04-494a-bead-a1637da982a5", "name": "Jana Svobodov\u00e1", "aadObjectId": "f8e95065-fa2e-5d74-9d05-00427847ac0c"}, "conversation": {"conversationType": "channel", "id": "19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2;messageid=a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "name": "General", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy channel thread reply", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}, "team": {"id": "af5152d2-7326-43a6-9cdd-a8daed814256"}, "channel": {"id": "23830495-f73e-4a56-918f-a26bf0200523"}}, "replyToId": "a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(3,'1924918a-2645-4dc7-ac12-3d59f6c55653','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','{"type": "message", "id": "1924918a-2645-4dc7-ac12-3d59f6c55653", "timestamp": "2026-11-30T14:12:14.867535Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "channel", "id": "19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2;messageid=a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "name": "General", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy agent channel thread reply", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}, "team": {"id": "af5152d2-7326-43a6-9cdd-a8daed814256"}, "channel": {"id": "23830495-f73e-4a56-918f-a26bf0200523"}}, "replyToId": "a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(4,'a210b8bf-4fb0-4157-b1c7-3e03fc6420b3','33df0496-0dbe-470f-a818-ee5f7780b0db','{"type": "message", "id": "a210b8bf-4fb0-4157-b1c7-3e03fc6420b3", "timestamp": "2026-11-30T14:12:14.896498Z", "from": {"id": "2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5", "name": "Alex Nov\u00e1k", "aadObjectId": "c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy group question", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(5,'91bed112-adb2-4617-8656-c9bac22b0168','33df0496-0dbe-470f-a818-ee5f7780b0db','{"type": "message", "id": "91bed112-adb2-4617-8656-c9bac22b0168", "timestamp": "2026-11-30T14:12:14.910565Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy group agent answer", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "replyToId": "a210b8bf-4fb0-4157-b1c7-3e03fc6420b3", "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(6,'d00d17df-659e-41fc-9a45-c7cb94de4c02','33df0496-0dbe-470f-a818-ee5f7780b0db','{"type": "message", "id": "d00d17df-659e-41fc-9a45-c7cb94de4c02", "timestamp": "2026-11-30T14:12:14.930797Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy group agent file", "attachments": [{"contentType": "application/vnd.microsoft.teams.file.download.info", "content": {"uniqueId": "233e2ff0-7cef-4a6a-b569-3d0dc8b19c70", "downloadUrl": "/api/files/233e2ff0-7cef-4a6a-b569-3d0dc8b19c70/content", "fileType": "png", "size": 70}, "name": "chart.png"}], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "replyToId": "a210b8bf-4fb0-4157-b1c7-3e03fc6420b3", "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(7,'9804bf12-0588-432f-b22a-59287e2dddcd','33df0496-0dbe-470f-a818-ee5f7780b0db','{"type": "message", "id": "9804bf12-0588-432f-b22a-59287e2dddcd", "timestamp": "2026-11-30T14:12:14.948237Z", "from": {"id": "5b9c1978-3f04-494a-bead-a1637da982a5", "name": "Jana Svobodov\u00e1", "aadObjectId": "f8e95065-fa2e-5d74-9d05-00427847ac0c"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy group follow-up", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(8,'a14308bd-da59-404a-8363-30b0d3797427','a847652b-1d9b-4724-a391-1e3beba26d2c','{"type": "message", "id": "a14308bd-da59-404a-8363-30b0d3797427", "timestamp": "2026-11-30T14:12:14.995759Z", "from": {"id": "2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5", "name": "Alex Nov\u00e1k", "aadObjectId": "c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd"}, "conversation": {"conversationType": "personal", "id": "a847652b-1d9b-4724-a391-1e3beba26d2c", "name": "Alex Nov\u00e1k, Agent A", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy personal hello", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "channelId": "msteams"}');
INSERT INTO "activity_revisions" VALUES(9,'5debbd86-05aa-46be-b0ae-0f1b678ab37f','a847652b-1d9b-4724-a391-1e3beba26d2c','{"type": "message", "id": "5debbd86-05aa-46be-b0ae-0f1b678ab37f", "timestamp": "2026-11-30T14:12:15.021026Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "personal", "id": "a847652b-1d9b-4724-a391-1e3beba26d2c", "name": "Alex Nov\u00e1k, Agent A", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy personal agent answer", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "replyToId": "a14308bd-da59-404a-8363-30b0d3797427", "channelId": "msteams"}');
CREATE TABLE agent_deliveries (
	id VARCHAR NOT NULL, 
	agent_id VARCHAR NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	activity JSON NOT NULL, 
	status VARCHAR NOT NULL, 
	attempts INTEGER NOT NULL, 
	error VARCHAR, 
	created_at VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(agent_id) REFERENCES agents (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id)
);
CREATE TABLE agent_file_capabilities (
	digest VARCHAR NOT NULL, 
	file_id VARCHAR NOT NULL, 
	agent_id VARCHAR NOT NULL, 
	expires_at INTEGER NOT NULL, 
	PRIMARY KEY (digest), 
	FOREIGN KEY(file_id) REFERENCES files (id), 
	FOREIGN KEY(agent_id) REFERENCES agents (id)
);
CREATE TABLE agents (
	id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	client_id VARCHAR NOT NULL, 
	endpoint_url VARCHAR NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	registration_name VARCHAR, 
	demo_key VARCHAR, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	UNIQUE (client_id), 
	UNIQUE (registration_name), 
	UNIQUE (demo_key)
);
INSERT INTO "agents" VALUES('dda05fa3-dc5f-4366-8015-c5f546b015b6','c40ec7aa-f349-46b1-bec1-a847dfdc817e','20000000-0000-4000-8000-000000000001','http://127.0.0.1:9101/api/messages',1,NULL,NULL);
INSERT INTO "agents" VALUES('49bacbae-30dd-4627-b6f2-b1044f2f3999','de101917-3367-4333-ba1b-12fe4bc8dc56','20000000-0000-4000-8000-000000000002','http://127.0.0.1:9102/api/messages',1,NULL,NULL);
CREATE TABLE channels (
	id VARCHAR NOT NULL, 
	team_id VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id), 
	UNIQUE (conversation_id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id)
);
INSERT INTO "channels" VALUES('23830495-f73e-4a56-918f-a26bf0200523','af5152d2-7326-43a6-9cdd-a8daed814256','General','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2');
CREATE TABLE chat_members (
	chat_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	PRIMARY KEY (chat_id, user_id), 
	FOREIGN KEY(chat_id) REFERENCES chats (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);
INSERT INTO "chat_members" VALUES('737cfd82-73f6-497e-a4c0-0a203d83b1d5','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5');
INSERT INTO "chat_members" VALUES('737cfd82-73f6-497e-a4c0-0a203d83b1d5','5b9c1978-3f04-494a-bead-a1637da982a5');
INSERT INTO "chat_members" VALUES('b1e5e925-5670-403a-bb1a-226fa9aad88c','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5');
INSERT INTO "chat_members" VALUES('b1e5e925-5670-403a-bb1a-226fa9aad88c','5b9c1978-3f04-494a-bead-a1637da982a5');
INSERT INTO "chat_members" VALUES('b1e5e925-5670-403a-bb1a-226fa9aad88c','c40ec7aa-f349-46b1-bec1-a847dfdc817e');
INSERT INTO "chat_members" VALUES('f254f88f-65ef-42d1-b5c3-5be72a82d9f3','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5');
INSERT INTO "chat_members" VALUES('f254f88f-65ef-42d1-b5c3-5be72a82d9f3','c40ec7aa-f349-46b1-bec1-a847dfdc817e');
CREATE TABLE chats (
	id VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (conversation_id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id)
);
INSERT INTO "chats" VALUES('737cfd82-73f6-497e-a4c0-0a203d83b1d5','Alex Novák, Jana Svobodová','4c0e87b6-6570-4c3e-a0f6-3b8a4f4e07f8');
INSERT INTO "chats" VALUES('b1e5e925-5670-403a-bb1a-226fa9aad88c','Legacy group','33df0496-0dbe-470f-a818-ee5f7780b0db');
INSERT INTO "chats" VALUES('f254f88f-65ef-42d1-b5c3-5be72a82d9f3','Alex Novák, Agent A','a847652b-1d9b-4724-a391-1e3beba26d2c');
CREATE TABLE conversations (
	id VARCHAR NOT NULL, 
	kind VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	team_id VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id)
);
INSERT INTO "conversations" VALUES('19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','channel','General','af5152d2-7326-43a6-9cdd-a8daed814256');
INSERT INTO "conversations" VALUES('4c0e87b6-6570-4c3e-a0f6-3b8a4f4e07f8','personal','Alex Novák, Jana Svobodová',NULL);
INSERT INTO "conversations" VALUES('33df0496-0dbe-470f-a818-ee5f7780b0db','groupChat','Legacy group',NULL);
INSERT INTO "conversations" VALUES('a847652b-1d9b-4724-a391-1e3beba26d2c','personal','Alex Novák, Agent A',NULL);
CREATE TABLE files (
	id VARCHAR NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	uploader_id VARCHAR NOT NULL, 
	message_id VARCHAR, 
	name VARCHAR NOT NULL, 
	size INTEGER NOT NULL, 
	content_type VARCHAR NOT NULL, 
	sha256 VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id), 
	FOREIGN KEY(uploader_id) REFERENCES users (id), 
	FOREIGN KEY(message_id) REFERENCES messages (id)
);
INSERT INTO "files" VALUES('956117db-7bbc-4a79-a2a3-f3013eed479d','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5',NULL,'sample.txt',12,'text/plain','8e13f6c598de092f99affe5c64d3aca48f4b4e0bea6e396bc257c40482674e3a');
INSERT INTO "files" VALUES('233e2ff0-7cef-4a6a-b569-3d0dc8b19c70','33df0496-0dbe-470f-a818-ee5f7780b0db','c40ec7aa-f349-46b1-bec1-a847dfdc817e','d00d17df-659e-41fc-9a45-c7cb94de4c02','chart.png',70,'image/png','c414cd0e204de974f73753c7e28d7638e7b3691bb8b1a2bab6b25bb7fed7ce77');
CREATE TABLE messages (
	sequence INTEGER NOT NULL, 
	id VARCHAR NOT NULL, 
	conversation_id VARCHAR NOT NULL, 
	author_id VARCHAR NOT NULL, 
	reply_to_id VARCHAR, 
	created_at VARCHAR NOT NULL, 
	updated_at VARCHAR, 
	deleted BOOLEAN NOT NULL, 
	activity JSON NOT NULL, 
	PRIMARY KEY (sequence), 
	UNIQUE (id), 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id), 
	FOREIGN KEY(author_id) REFERENCES users (id), 
	FOREIGN KEY(reply_to_id) REFERENCES messages (id)
);
INSERT INTO "messages" VALUES(1,'a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5',NULL,'2026-11-30T14:12:14.730846Z',NULL,0,'{"type": "message", "id": "a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "timestamp": "2026-11-30T14:12:14.730846Z", "from": {"id": "2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5", "name": "Alex Nov\u00e1k", "aadObjectId": "c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd"}, "conversation": {"conversationType": "channel", "id": "19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2", "name": "General", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Hello", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}, "team": {"id": "af5152d2-7326-43a6-9cdd-a8daed814256"}, "channel": {"id": "23830495-f73e-4a56-918f-a26bf0200523"}}, "channelId": "msteams"}');
INSERT INTO "messages" VALUES(2,'5a0517d1-3278-4d26-8798-ee5ef24b9591','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','5b9c1978-3f04-494a-bead-a1637da982a5','a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05','2026-11-30T14:12:14.845014Z',NULL,0,'{"type": "message", "id": "5a0517d1-3278-4d26-8798-ee5ef24b9591", "timestamp": "2026-11-30T14:12:14.845014Z", "from": {"id": "5b9c1978-3f04-494a-bead-a1637da982a5", "name": "Jana Svobodov\u00e1", "aadObjectId": "f8e95065-fa2e-5d74-9d05-00427847ac0c"}, "conversation": {"conversationType": "channel", "id": "19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2;messageid=a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "name": "General", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy channel thread reply", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}, "team": {"id": "af5152d2-7326-43a6-9cdd-a8daed814256"}, "channel": {"id": "23830495-f73e-4a56-918f-a26bf0200523"}}, "replyToId": "a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "channelId": "msteams"}');
INSERT INTO "messages" VALUES(3,'1924918a-2645-4dc7-ac12-3d59f6c55653','19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2','c40ec7aa-f349-46b1-bec1-a847dfdc817e','a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05','2026-11-30T14:12:14.867535Z',NULL,0,'{"type": "message", "id": "1924918a-2645-4dc7-ac12-3d59f6c55653", "timestamp": "2026-11-30T14:12:14.867535Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "channel", "id": "19:23830495-f73e-4a56-918f-a26bf0200523@thread.tacv2;messageid=a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "name": "General", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy agent channel thread reply", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}, "team": {"id": "af5152d2-7326-43a6-9cdd-a8daed814256"}, "channel": {"id": "23830495-f73e-4a56-918f-a26bf0200523"}}, "replyToId": "a5ef39b5-4aaf-4a55-b651-2ecfb7d3ac05", "channelId": "msteams"}');
INSERT INTO "messages" VALUES(4,'a210b8bf-4fb0-4157-b1c7-3e03fc6420b3','33df0496-0dbe-470f-a818-ee5f7780b0db','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5',NULL,'2026-11-30T14:12:14.896498Z',NULL,0,'{"type": "message", "id": "a210b8bf-4fb0-4157-b1c7-3e03fc6420b3", "timestamp": "2026-11-30T14:12:14.896498Z", "from": {"id": "2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5", "name": "Alex Nov\u00e1k", "aadObjectId": "c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy group question", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "channelId": "msteams"}');
INSERT INTO "messages" VALUES(5,'91bed112-adb2-4617-8656-c9bac22b0168','33df0496-0dbe-470f-a818-ee5f7780b0db','c40ec7aa-f349-46b1-bec1-a847dfdc817e','a210b8bf-4fb0-4157-b1c7-3e03fc6420b3','2026-11-30T14:12:14.910565Z',NULL,0,'{"type": "message", "id": "91bed112-adb2-4617-8656-c9bac22b0168", "timestamp": "2026-11-30T14:12:14.910565Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy group agent answer", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "replyToId": "a210b8bf-4fb0-4157-b1c7-3e03fc6420b3", "channelId": "msteams"}');
INSERT INTO "messages" VALUES(6,'d00d17df-659e-41fc-9a45-c7cb94de4c02','33df0496-0dbe-470f-a818-ee5f7780b0db','c40ec7aa-f349-46b1-bec1-a847dfdc817e','a210b8bf-4fb0-4157-b1c7-3e03fc6420b3','2026-11-30T14:12:14.930797Z',NULL,0,'{"type": "message", "id": "d00d17df-659e-41fc-9a45-c7cb94de4c02", "timestamp": "2026-11-30T14:12:14.930797Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy group agent file", "attachments": [{"contentType": "application/vnd.microsoft.teams.file.download.info", "content": {"uniqueId": "233e2ff0-7cef-4a6a-b569-3d0dc8b19c70", "downloadUrl": "/api/files/233e2ff0-7cef-4a6a-b569-3d0dc8b19c70/content", "fileType": "png", "size": 70}, "name": "chart.png"}], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "replyToId": "a210b8bf-4fb0-4157-b1c7-3e03fc6420b3", "channelId": "msteams"}');
INSERT INTO "messages" VALUES(7,'9804bf12-0588-432f-b22a-59287e2dddcd','33df0496-0dbe-470f-a818-ee5f7780b0db','5b9c1978-3f04-494a-bead-a1637da982a5',NULL,'2026-11-30T14:12:14.948237Z',NULL,0,'{"type": "message", "id": "9804bf12-0588-432f-b22a-59287e2dddcd", "timestamp": "2026-11-30T14:12:14.948237Z", "from": {"id": "5b9c1978-3f04-494a-bead-a1637da982a5", "name": "Jana Svobodov\u00e1", "aadObjectId": "f8e95065-fa2e-5d74-9d05-00427847ac0c"}, "conversation": {"conversationType": "groupChat", "id": "33df0496-0dbe-470f-a818-ee5f7780b0db", "name": "Legacy group", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy group follow-up", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "channelId": "msteams"}');
INSERT INTO "messages" VALUES(8,'a14308bd-da59-404a-8363-30b0d3797427','a847652b-1d9b-4724-a391-1e3beba26d2c','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5',NULL,'2026-11-30T14:12:14.995759Z',NULL,0,'{"type": "message", "id": "a14308bd-da59-404a-8363-30b0d3797427", "timestamp": "2026-11-30T14:12:14.995759Z", "from": {"id": "2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5", "name": "Alex Nov\u00e1k", "aadObjectId": "c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd"}, "conversation": {"conversationType": "personal", "id": "a847652b-1d9b-4724-a391-1e3beba26d2c", "name": "Alex Nov\u00e1k, Agent A", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "text": "Legacy personal hello", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "channelId": "msteams"}');
INSERT INTO "messages" VALUES(9,'5debbd86-05aa-46be-b0ae-0f1b678ab37f','a847652b-1d9b-4724-a391-1e3beba26d2c','c40ec7aa-f349-46b1-bec1-a847dfdc817e','a14308bd-da59-404a-8363-30b0d3797427','2026-11-30T14:12:15.021026Z',NULL,0,'{"type": "message", "id": "5debbd86-05aa-46be-b0ae-0f1b678ab37f", "timestamp": "2026-11-30T14:12:15.021026Z", "serviceUrl": "http://127.0.0.1:5173", "from": {"id": "28:20000000-0000-4000-8000-000000000001", "name": "Agent A"}, "conversation": {"conversationType": "personal", "id": "a847652b-1d9b-4724-a391-1e3beba26d2c", "name": "Alex Nov\u00e1k, Agent A", "tenantId": "11111111-1111-4111-8111-111111111111"}, "textFormat": "markdown", "locale": "en-US", "text": "Legacy personal agent answer", "attachments": [], "entities": [], "channelData": {"tenant": {"id": "11111111-1111-4111-8111-111111111111"}}, "replyToId": "a14308bd-da59-404a-8363-30b0d3797427", "channelId": "msteams"}');
CREATE TABLE reactions (
	message_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	emoji VARCHAR NOT NULL, 
	PRIMARY KEY (message_id, user_id, emoji), 
	FOREIGN KEY(message_id) REFERENCES messages (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);
CREATE TABLE team_members (
	team_id VARCHAR NOT NULL, 
	user_id VARCHAR NOT NULL, 
	PRIMARY KEY (team_id, user_id), 
	FOREIGN KEY(team_id) REFERENCES teams (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);
INSERT INTO "team_members" VALUES('af5152d2-7326-43a6-9cdd-a8daed814256','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5');
INSERT INTO "team_members" VALUES('af5152d2-7326-43a6-9cdd-a8daed814256','5b9c1978-3f04-494a-bead-a1637da982a5');
INSERT INTO "team_members" VALUES('af5152d2-7326-43a6-9cdd-a8daed814256','c40ec7aa-f349-46b1-bec1-a847dfdc817e');
CREATE TABLE teams (
	id VARCHAR NOT NULL, 
	name VARCHAR NOT NULL, 
	owner_id VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
INSERT INTO "teams" VALUES('af5152d2-7326-43a6-9cdd-a8daed814256','Engineering','2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5');
CREATE TABLE users (
	id VARCHAR NOT NULL, 
	source VARCHAR NOT NULL, 
	subject VARCHAR, 
	tenant_id VARCHAR NOT NULL, 
	upn VARCHAR NOT NULL, 
	display_name VARCHAR NOT NULL, 
	roles JSON NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (source, subject), 
	UNIQUE (source, upn)
);
INSERT INTO "users" VALUES('2235ef4e-a4b3-4a8e-9ca3-0e8722ddf1f5','test-oidc','c1cb57c8-c3fc-53d3-80cc-8e9f22c283bd','11111111-1111-4111-8111-111111111111','alex.novak@simulator.test','Alex Novák','["User", "Admin"]');
INSERT INTO "users" VALUES('5b9c1978-3f04-494a-bead-a1637da982a5','test-oidc','f8e95065-fa2e-5d74-9d05-00427847ac0c','11111111-1111-4111-8111-111111111111','jana.svobodova@simulator.test','Jana Svobodová','["User"]');
INSERT INTO "users" VALUES('e36e3474-4d0d-407d-8e8a-de698deca6c7','test-oidc','e65b898a-5f3b-563f-b1dc-bd5ab68a5837','11111111-1111-4111-8111-111111111111','petr.dvorak@simulator.test','Petr Dvořák','["User"]');
INSERT INTO "users" VALUES('b79480d8-22a4-4fe6-a48f-5f5b72b18608','test-oidc','a544cc9a-771b-547d-9943-3ff0fc134101','11111111-1111-4111-8111-111111111111','admin@simulator.test','Simulátor Admin','["User", "Admin"]');
INSERT INTO "users" VALUES('c40ec7aa-f349-46b1-bec1-a847dfdc817e','agent','dda05fa3-dc5f-4366-8015-c5f546b015b6','11111111-1111-4111-8111-111111111111','dda05fa3-dc5f-4366-8015-c5f546b015b6@agents.simulator','Agent A','[]');
INSERT INTO "users" VALUES('de101917-3367-4333-ba1b-12fe4bc8dc56','agent','49bacbae-30dd-4627-b6f2-b1044f2f3999','11111111-1111-4111-8111-111111111111','49bacbae-30dd-4627-b6f2-b1044f2f3999@agents.simulator','Agent B','[]');
CREATE INDEX ix_messages_conversation_id ON messages (conversation_id);
CREATE INDEX ix_agent_deliveries_agent_id ON agent_deliveries (agent_id);
CREATE INDEX ix_activity_revisions_conversation_id ON activity_revisions (conversation_id);
CREATE INDEX ix_files_conversation_id ON files (conversation_id);
CREATE INDEX ix_agent_file_capabilities_file_id ON agent_file_capabilities (file_id);
COMMIT;
