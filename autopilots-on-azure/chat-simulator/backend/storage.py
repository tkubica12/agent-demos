from pathlib import Path
from typing import BinaryIO, Iterator, Protocol
from uuid import UUID


class FileStorage(Protocol):
    def begin(self, file_id: str) -> BinaryIO: ...
    def complete(self, file_id: str) -> None: ...
    def discard(self, file_id: str) -> None: ...
    def exists(self, file_id: str) -> bool: ...
    def read_chunks(self, file_id: str) -> Iterator[bytes]: ...


class LocalFileStorage:
    """Opaque server IDs, never client filenames, determine storage paths.

    New files and their .partial temporaries are written only under root. Reads and discards also
    look in legacy_root, so files written before a storage move stay available without migration.
    """

    def __init__(self, root: Path, legacy_root: Path | None = None):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        legacy = legacy_root.resolve() if legacy_root is not None else None
        self.roots = (self.root,) if legacy in {None, self.root} else (self.root, legacy)

    def path(self, file_id: str, root: Path | None = None):
        if str(UUID(file_id)) != file_id:
            raise ValueError("Invalid storage ID")
        return (root or self.root) / file_id

    def located(self, file_id: str):
        return next((path for root in self.roots if (path := self.path(file_id, root)).is_file()), None)

    def begin(self, file_id: str):
        return self.path(file_id).with_suffix(".partial").open("xb")

    def complete(self, file_id: str):
        self.path(file_id).with_suffix(".partial").replace(self.path(file_id))

    def discard(self, file_id: str):
        for root in self.roots:
            self.path(file_id, root).with_suffix(".partial").unlink(missing_ok=True)
            self.path(file_id, root).unlink(missing_ok=True)

    def exists(self, file_id: str):
        return self.located(file_id) is not None

    def read_chunks(self, file_id: str):
        path = self.located(file_id)
        if path is None:
            raise FileNotFoundError(file_id)
        with path.open("rb") as source:
            while chunk := source.read(256 * 1024):
                yield chunk
