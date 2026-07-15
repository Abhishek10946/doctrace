"""Document store abstraction for large, schema-flexible JSON payloads.

Relational rows (SQLite/SQLAlchemy) hold entities, relationships, and
queryable metadata. Bulky artefacts — full parse trees, table cell grids,
raw LLM exchanges — live in a key/value document store behind the
:class:`DocumentStore` protocol with two interchangeable implementations:

* :class:`JsonDocumentStore` — zero-dependency filesystem store; the default
  for development, CI, and single-node deployments.
* :class:`MongoDocumentStore` — MongoDB-backed store for shared/scaled
  deployments (enabled via ``DOC_STORE_BACKEND=mongo``).

Keys are hierarchical strings such as ``versions/{id}/tree``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from app.core.config import DocStoreBackend, Settings
from app.core.exceptions import DocumentStoreError
from app.core.logging import get_logger
from app.utils.files import ensure_dir

logger = get_logger("db.document_store")

_KEY_RE = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")


def _validate_key(key: str) -> str:
    if not _KEY_RE.match(key) or ".." in key:
        raise DocumentStoreError(f"Invalid document-store key: {key!r}")
    return key


@runtime_checkable
class DocumentStore(Protocol):
    """Minimal key/value contract for JSON-serialisable payloads."""

    def put(self, key: str, value: Any) -> None: ...

    def get(self, key: str) -> Any | None: ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class JsonDocumentStore:
    """Filesystem-backed store writing one ``<key>.json`` file per key."""

    def __init__(self, root: Path) -> None:
        self._root = ensure_dir(Path(root))

    def _path(self, key: str) -> Path:
        return self._root / (_validate_key(key) + ".json")

    def put(self, key: str, value: Any) -> None:
        path = self._path(key)
        ensure_dir(path.parent)
        tmp = path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)  # atomic on POSIX
        except OSError as exc:  # pragma: no cover - disk failures
            raise DocumentStoreError(f"Failed writing key {key!r}: {exc}") from exc

    def get(self, key: str) -> Any | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DocumentStoreError(f"Failed reading key {key!r}: {exc}") from exc

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class MongoDocumentStore:
    """MongoDB-backed store keyed on ``_id``; payload stored under ``data``."""

    def __init__(self, uri: str, database: str, collection: str = "blobs") -> None:
        try:
            from pymongo import MongoClient
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise DocumentStoreError("pymongo is required for the mongo backend.") from exc
        self._client: Any = MongoClient(uri, serverSelectionTimeoutMS=4000)
        self._collection = self._client[database][collection]

    def put(self, key: str, value: Any) -> None:
        try:
            self._collection.replace_one(
                {"_id": _validate_key(key)}, {"_id": key, "data": value}, upsert=True
            )
        except Exception as exc:  # noqa: BLE001 - pymongo error hierarchy is broad
            raise DocumentStoreError(f"Mongo write failed for {key!r}: {exc}") from exc

    def get(self, key: str) -> Any | None:
        try:
            doc = self._collection.find_one({"_id": _validate_key(key)})
        except Exception as exc:  # noqa: BLE001
            raise DocumentStoreError(f"Mongo read failed for {key!r}: {exc}") from exc
        return None if doc is None else doc.get("data")

    def delete(self, key: str) -> None:
        try:
            self._collection.delete_one({"_id": _validate_key(key)})
        except Exception as exc:  # noqa: BLE001
            raise DocumentStoreError(f"Mongo delete failed for {key!r}: {exc}") from exc

    def exists(self, key: str) -> bool:
        return self.get(key) is not None


def build_document_store(settings: Settings) -> DocumentStore:
    """Factory selecting the configured backend."""
    if settings.doc_store_backend is DocStoreBackend.MONGO:
        logger.info("Document store: MongoDB (%s/%s)", settings.mongo_uri, settings.mongo_db)
        return MongoDocumentStore(settings.mongo_uri, settings.mongo_db)
    logger.info("Document store: JSON files (%s)", settings.resolved_json_store_dir)
    return JsonDocumentStore(settings.resolved_json_store_dir)


# --- Well-known key builders -------------------------------------------------

def tree_key(version_id: str) -> str:
    return f"versions/{version_id}/tree"


def table_key(version_id: str, node_id: str) -> str:
    return f"versions/{version_id}/tables/{node_id}"


def diff_node_map_key(from_version_id: str, to_version_id: str) -> str:
    """Store key for the full old->new node transition map of one diff."""
    return f"diffs/{from_version_id}__{to_version_id}/node_map"


def generation_raw_key(generation_id: str) -> str:
    return f"generations/{generation_id}/raw"
