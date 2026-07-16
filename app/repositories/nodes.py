"""Node repository: hierarchy persistence and structural queries."""

from __future__ import annotations

from sqlalchemy import func, select

from app.core.exceptions import NotFoundError
from app.models import Node, NodeType
from app.repositories.base import BaseRepository, PageResult


class NodeRepository(BaseRepository):
    def bulk_add(self, nodes: list[Node]) -> None:
        self.db.add_all(nodes)
        self.db.flush()

    def get(self, node_id: str) -> Node:
        node = self.db.get(Node, node_id)
        if node is None:
            raise NotFoundError(f"Node {node_id} not found.")
        return node

    def by_ids(self, node_ids: list[str]) -> list[Node]:
        if not node_ids:
            return []
        return list(
            self.db.execute(select(Node).where(Node.id.in_(node_ids))).scalars()
        )

    def for_version(self, version_id: str) -> list[Node]:
        return list(
            self.db.execute(
                select(Node).where(Node.version_id == version_id).order_by(Node.seq)
            ).scalars()
        )

    def children_of(self, node_id: str) -> list[Node]:
        return list(
            self.db.execute(
                select(Node).where(Node.parent_id == node_id).order_by(Node.seq)
            ).scalars()
        )

    def roots_for_version(self, version_id: str) -> list[Node]:
        return list(
            self.db.execute(
                select(Node)
                .where(Node.version_id == version_id, Node.parent_id.is_(None))
                .order_by(Node.seq)
            ).scalars()
        )

    def search(
        self,
        version_id: str,
        *,
        node_type: NodeType | None,
        query: str | None,
        parent_id: str | None,
        page: int,
        size: int,
    ) -> PageResult[Node]:
        stmt = select(Node).where(Node.version_id == version_id)
        if node_type is not None:
            stmt = stmt.where(Node.node_type == node_type)
        if parent_id is not None:
            stmt = stmt.where(Node.parent_id == parent_id)
        if query:
            stmt = stmt.where(Node.text.ilike(f"%{query}%"))
        stmt = stmt.order_by(Node.seq)
        return self.paginate(stmt, page=page, size=size)

    def counts_by_type(self, version_id: str) -> dict[str, int]:
        rows = self.db.execute(
            select(Node.node_type, func.count())
            .where(Node.version_id == version_id)
            .group_by(Node.node_type)
        ).all()
        return {
            (nt.value if isinstance(nt, NodeType) else str(nt)): count
            for nt, count in rows
        }

    def search_across(
        self,
        *,
        query: str,
        version_id: str | None,
        document_ids: list[str] | None,
        limit: int,
    ) -> tuple[list[Node], int]:
        from app.models import DocumentVersion

        stmt = select(Node).where(Node.text.ilike(f"%{query}%"))
        count_stmt = select(func.count(Node.id)).where(Node.text.ilike(f"%{query}%"))
        if version_id:
            stmt = stmt.where(Node.version_id == version_id)
            count_stmt = count_stmt.where(Node.version_id == version_id)
        elif document_ids:
            sub = select(DocumentVersion.id).where(
                DocumentVersion.document_id.in_(document_ids)
            )
            stmt = stmt.where(Node.version_id.in_(sub))
            count_stmt = count_stmt.where(Node.version_id.in_(sub))
        total = self.db.execute(count_stmt).scalar_one()
        items = list(self.db.execute(stmt.order_by(Node.seq).limit(limit)).scalars())
        return items, total
