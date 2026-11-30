import hashlib
import re

from fastapi import HTTPException, Request
from python_multipart import MultipartParser
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header


IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
MULTIPART_OVERHEAD = 64 * 1024


def too_large(limit, subject="File"):
    return HTTPException(413, f"{subject} exceeds the {limit / (1024 * 1024):g} MB ({limit} bytes) limit")


def sniff_image(head):
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def content_type(declared, head):
    """Image types come from the file signature so agents can rely on them; other types stay as declared."""
    sniffed = sniff_image(head)
    if sniffed:
        return sniffed
    return "application/octet-stream" if declared in IMAGE_TYPES else declared


def file_metadata(name, mime):
    if not isinstance(name, str) or not 1 <= len(name) <= 255 or any(
        ord(c) < 32 or ord(c) == 127 for c in name
    ):
        raise HTTPException(422, "Invalid filename")
    if not isinstance(mime, str) or not re.fullmatch(r"[a-zA-Z0-9!#$&^_.+-]+/[a-zA-Z0-9!#$&^_.+-]+", mime):
        mime = "application/octet-stream"
    return name, mime.lower()


def store_bytes(storage, file_id, payload, limit, name, mime):
    name, mime = file_metadata(name, mime)
    if len(payload) > limit:
        raise too_large(limit)
    try:
        with storage.begin(file_id) as output:
            for start in range(0, len(payload), 256 * 1024):
                output.write(payload[start:start + 256 * 1024])
        storage.complete(file_id)
    except BaseException:
        storage.discard(file_id)
        raise
    return {"name": name, "size": len(payload), "content_type": content_type(mime, payload[:12]),
            "sha256": hashlib.sha256(payload).hexdigest()}


async def receive_file(request: Request, storage, file_id, limit):
    content_type_header = request.headers.get("content-type", "")
    media_type, options = parse_options_header(content_type_header)
    boundary = options.get(b"boundary")
    if media_type != b"multipart/form-data" or not boundary or len(boundary) > 200:
        raise HTTPException(422, "Use multipart/form-data with a file field")
    declared_length = request.headers.get("content-length", "")
    if declared_length.isdigit() and int(declared_length) > limit + MULTIPART_OVERHEAD:
        raise too_large(limit)
    size = 0
    total = 0
    parts = 0
    finished = False
    name = None
    mime = "application/octet-stream"
    head = bytearray()
    headers = {}
    header_name = bytearray()
    header_value = bytearray()
    header_bytes = 0
    digest = hashlib.sha256()
    output = storage.begin(file_id)

    def part_begin():
        nonlocal parts
        parts += 1
        if parts != 1:
            raise HTTPException(422, "Exactly one file field is required")

    def header_field(data, start, end):
        nonlocal header_bytes
        header_bytes += end - start
        if header_bytes > 16 * 1024:
            raise HTTPException(422, "Multipart headers too large")
        header_name.extend(data[start:end])

    def header_data(data, start, end):
        nonlocal header_bytes
        header_bytes += end - start
        if header_bytes > 16 * 1024:
            raise HTTPException(422, "Multipart headers too large")
        header_value.extend(data[start:end])

    def header_end():
        headers[bytes(header_name).lower()] = bytes(header_value)
        header_name.clear()
        header_value.clear()

    def headers_finished():
        nonlocal name, mime
        disposition, fields = parse_options_header(headers.get(b"content-disposition", b""))
        raw_name = fields.get(b"filename")
        if disposition != b"form-data" or fields.get(b"name") != b"file" or raw_name is None:
            raise HTTPException(422, "Exactly one file field is required")
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(422, "Filename must be UTF-8") from None
        raw_mime = headers.get(b"content-type", b"application/octet-stream").decode("ascii", "ignore")
        name, mime = file_metadata(name, raw_mime)

    def part_data(data, start, end):
        nonlocal size
        size += end - start
        if size > limit:
            raise too_large(limit)
        if len(head) < 12:
            head.extend(data[start:min(end, start + 12 - len(head))])
        output.write(data[start:end])
        digest.update(data[start:end])

    def end():
        nonlocal finished
        finished = True

    parser = MultipartParser(boundary, {
        "on_part_begin": part_begin, "on_header_field": header_field,
        "on_header_value": header_data, "on_header_end": header_end,
        "on_headers_finished": headers_finished, "on_part_data": part_data, "on_end": end,
    })
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > limit + MULTIPART_OVERHEAD:
                raise too_large(limit)
            parser.write(chunk)
        parser.finalize()
        if not finished or name is None or parts != 1:
            raise HTTPException(422, "Incomplete multipart file")
        output.close()
        storage.complete(file_id)
        return {"name": name, "size": size, "content_type": content_type(mime, bytes(head)),
                "sha256": digest.hexdigest()}
    except MultipartParseError:
        output.close()
        storage.discard(file_id)
        raise HTTPException(422, "Malformed multipart file") from None
    except (HTTPException, OSError, RuntimeError):
        output.close()
        storage.discard(file_id)
        raise
    finally:
        output.close()
