"""Hierarchical Scrivener-style Binder backed by binder.yaml."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from rocin.core.frontmatter import safe_load_yaml
from rocin.core.icloud import (
    find_evicted_markdown,
    is_icloud_evicted,
    materialize_icloud_file,
)
from rocin.core.io_utils import file_lock
from rocin.core.workspace import (
    RESERVED_NON_NOTE_DIRS,
    Workspace,
    atomic_write_text,
    ensure_no_symlink_components,
)


MAX_BINDER_DEPTH = 32
MAX_BINDER_NODES = 5000


@dataclass
class BinderNode:
    id: str
    title: str
    node_type: Literal["folder", "file"]
    path: str | None = None
    children: list[BinderNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "type": self.node_type,
            "title": self.title,
        }
        if self.path is not None:
            data["path"] = self.path
        if self.node_type == "folder":
            data["children"] = [child.to_dict() for child in self.children]
        return data

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], _depth: int = 0, _counter: list[int] | None = None
    ) -> BinderNode:
        if _depth > MAX_BINDER_DEPTH:
            raise ValueError(f"Binder nesting exceeds maximum depth ({MAX_BINDER_DEPTH}).")
        counter = _counter if _counter is not None else [0]
        counter[0] += 1
        if counter[0] > MAX_BINDER_NODES:
            raise ValueError(f"Binder exceeds maximum node count ({MAX_BINDER_NODES}).")
        node_type: Literal["folder", "file"] = (
            "folder" if data.get("type") == "folder" else "file"
        )
        raw_children = data.get("children", [])
        children = [
            cls.from_dict(child, _depth=_depth + 1, _counter=counter)
            for child in (raw_children if isinstance(raw_children, list) else [])
            if isinstance(child, dict)
        ]
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:8]),
            title=str(data.get("title") or "Untitled"),
            node_type=node_type,
            path=str(data["path"]) if data.get("path") else None,
            children=children,
        )


class Binder:
    """Manages ordered manuscript hierarchy and auto-discovers untracked files."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.draft: list[BinderNode] = []
        self._corrupt_source: bool = False
        self.load()

    def load(self) -> None:
        self.draft = []
        self._corrupt_source = False
        if is_icloud_evicted(self.workspace.binder_path) and not materialize_icloud_file(
            self.workspace.binder_path, timeout=2.0
        ):
            self._sync_untracked_draft_files()
            return
        if self.workspace.binder_path.is_symlink():
            self._sync_untracked_draft_files()
            return
        if self.workspace.binder_path.exists():
            try:
                raw = self.workspace.binder_path.read_text(encoding="utf-8", errors="replace")
                data = safe_load_yaml(raw) or {}
                if isinstance(data, dict) and isinstance(data.get("draft"), list):
                    counter = [0]
                    self.draft = [
                        BinderNode.from_dict(item, _counter=counter)
                        for item in data["draft"]
                        if isinstance(item, dict)
                    ]
                elif raw.strip():
                    self._corrupt_source = True
            except (OSError, yaml.YAMLError, ValueError, TypeError, RecursionError):
                self.draft = []
                self._corrupt_source = True

        self._prune_missing_files(self.draft)
        self._sync_untracked_draft_files()

    def resolve_node_path(self, rel_path: str) -> Path | None:
        """Resolve a binder .md path strictly inside workspace.base_dir without hidden dirs or symlinks."""
        if not rel_path or "\x00" in rel_path:
            return None
        candidate_rel = Path(rel_path)
        if candidate_rel.is_absolute() or ".." in candidate_rel.parts or not candidate_rel.parts:
            return None
        if any(part.startswith(".") for part in candidate_rel.parts):
            return None
        if len(candidate_rel.parts) >= 2 and candidate_rel.parts[0].lower() in RESERVED_NON_NOTE_DIRS:
            return None
        if candidate_rel.suffix.lower() != ".md":
            return None
        full = self.workspace.base_dir / candidate_rel
        try:
            ensure_no_symlink_components(full, self.workspace.base_dir, allow_root=False)
        except ValueError:
            return None
        return full

    # Compatibility alias preserved for existing callers
    _resolve_safe_node_path = resolve_node_path

    def _prune_missing_files(self, nodes: list[BinderNode]) -> None:
        kept: list[BinderNode] = []
        for node in nodes:
            if node.node_type == "file" and node.path:
                full = self.resolve_node_path(node.path)
                if full is None:
                    continue
                if not full.exists():
                    if is_icloud_evicted(full):
                        # Preserve evicted iCloud scenes in their exact Binder position
                        kept.append(node)
                    continue
                if not full.is_file():
                    continue
                note = self.workspace.load_note(full)
                node.title = note.title
            elif node.node_type == "folder":
                self._prune_missing_files(node.children)
            kept.append(node)
        nodes[:] = kept

    def _tracked_paths(self, nodes: list[BinderNode]) -> set[str]:
        tracked: set[str] = set()
        for node in nodes:
            if node.node_type == "file" and node.path:
                tracked.add(node.path)
            elif node.node_type == "folder":
                tracked.update(self._tracked_paths(node.children))
        return tracked

    def _sync_untracked_draft_files(self) -> None:
        draft_dir = self.workspace.draft_dir
        if not draft_dir.exists():
            return
        tracked = self._tracked_paths(self.draft)
        for path in sorted(draft_dir.rglob("*.md")):
            if path.is_symlink() or not path.is_file():
                continue
            if any(part.startswith(".") for part in path.relative_to(draft_dir).parts):
                continue
            rel = path.resolve().relative_to(self.workspace.base_dir.resolve()).as_posix()
            if rel not in tracked:
                note = self.workspace.load_note(path)
                self.draft.append(
                    BinderNode(
                        id=uuid.uuid4().hex[:8],
                        title=note.title,
                        node_type="file",
                        path=rel,
                    )
                )
                tracked.add(rel)
        for logical in find_evicted_markdown(draft_dir, recursive=True):
            rel = logical.resolve().relative_to(self.workspace.base_dir.resolve()).as_posix()
            if rel not in tracked:
                self.draft.append(
                    BinderNode(
                        id=uuid.uuid4().hex[:8],
                        title=logical.stem,
                        node_type="file",
                        path=rel,
                    )
                )
                tracked.add(rel)

    def save(self) -> None:
        with file_lock(self.workspace.binder_path):
            if is_icloud_evicted(self.workspace.binder_path) and not materialize_icloud_file(
                self.workspace.binder_path, timeout=2.0
            ):
                # Refuse to overwrite an offloaded binder.yaml with a conflicting local file
                return
            if self._corrupt_source and self.workspace.binder_path.exists() and not self.workspace.binder_path.is_symlink():
                # Preserve corrupt binder.yaml before writing recovered structure so nothing is lost silently.
                backup_path = self.workspace.binder_path.with_name("binder.yaml.corrupt")
                try:
                    if not backup_path.is_symlink():
                        atomic_write_text(
                            backup_path,
                            self.workspace.binder_path.read_text(encoding="utf-8", errors="replace"),
                        )
                except OSError:
                    pass
                self._corrupt_source = False
            payload = {
                "version": 1,
                "draft": [node.to_dict() for node in self.draft],
            }
            dumped = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
            atomic_write_text(self.workspace.binder_path, dumped)

    def _find_parent_list(
        self, node_id: str, nodes: list[BinderNode]
    ) -> tuple[list[BinderNode] | None, int]:
        for idx, node in enumerate(nodes):
            if node.id == node_id:
                return nodes, idx
            if node.node_type == "folder":
                parent, child_idx = self._find_parent_list(node_id, node.children)
                if parent is not None:
                    return parent, child_idx
        return None, -1

    def find_node(self, node_id: str) -> BinderNode | None:
        parent, idx = self._find_parent_list(node_id, self.draft)
        if parent is None:
            return None
        return parent[idx]

    def add_folder(self, title: str, parent_id: str | None = None) -> BinderNode:
        clean = title.strip() or "Untitled Chapter"
        node = BinderNode(id=uuid.uuid4().hex[:8], title=clean, node_type="folder")
        if parent_id:
            parent_node = self.find_node(parent_id)
            if parent_node and parent_node.node_type == "folder":
                parent_node.children.append(node)
            else:
                self.draft.append(node)
        else:
            self.draft.append(node)
        self.save()
        return node

    def add_file(self, path: Path, title: str | None = None, parent_id: str | None = None) -> BinderNode:
        rel = path.resolve().relative_to(self.workspace.base_dir.resolve()).as_posix()
        # Avoid duplicate registration
        for existing in self.iter_all_nodes():
            if existing.node_type == "file" and existing.path == rel:
                return existing

        note = self.workspace.load_note(path)
        node = BinderNode(
            id=uuid.uuid4().hex[:8],
            title=title or note.title,
            node_type="file",
            path=rel,
        )
        if parent_id:
            parent_node = self.find_node(parent_id)
            if parent_node and parent_node.node_type == "folder":
                parent_node.children.append(node)
            else:
                self.draft.append(node)
        else:
            self.draft.append(node)
        self.save()
        return node

    def rename_node(self, node_id: str, new_title: str) -> bool:
        node = self.find_node(node_id)
        clean = " ".join(new_title.splitlines()).strip()
        if node is None or not clean:
            return False
        if node.node_type == "file" and node.path:
            full = self.resolve_node_path(node.path)
            if full is not None and full.exists():
                self.workspace.rename_note_title(full, clean)
        node.title = clean
        self.save()
        return True

    def list_folders(self, exclude_subtree_of: str | None = None) -> list[tuple[str, str]]:
        """Return [(folder_id, indented_title), ...] for valid move destinations."""
        folders: list[tuple[str, str]] = []

        def walk(nodes: list[BinderNode], depth: int) -> None:
            for node in nodes:
                if node.id == exclude_subtree_of:
                    continue
                if node.node_type == "folder":
                    prefix = "  " * depth
                    folders.append((node.id, f"{prefix}▸ {node.title}"))
                    walk(node.children, depth + 1)

        walk(self.draft, 0)
        return folders

    def move_node(self, node_id: str, direction: Literal["up", "down"]) -> bool:
        parent, idx = self._find_parent_list(node_id, self.draft)
        if parent is None:
            return False
        if direction == "up" and idx > 0:
            parent[idx - 1], parent[idx] = parent[idx], parent[idx - 1]
            self.save()
            return True
        if direction == "down" and idx < len(parent) - 1:
            parent[idx + 1], parent[idx] = parent[idx], parent[idx + 1]
            self.save()
            return True
        return False

    def move_into_folder(self, node_id: str, target_folder_id: str | None) -> bool:
        if node_id == target_folder_id:
            return False
        parent, idx = self._find_parent_list(node_id, self.draft)
        if parent is None:
            return False
        node = parent[idx]
        if target_folder_id is None:
            parent.pop(idx)
            self.draft.append(node)
            self.save()
            return True

        target = self.find_node(target_folder_id)
        if target is None or target.node_type != "folder":
            return False
        # Prevent moving a folder into one of its own descendants
        if node.node_type == "folder":
            desc_parent, _ = self._find_parent_list(target_folder_id, node.children)
            if desc_parent is not None:
                return False

        parent.pop(idx)
        target.children.append(node)
        self.save()
        return True

    def remove_node(self, node_id: str, promote_children: bool = False) -> bool:
        parent, idx = self._find_parent_list(node_id, self.draft)
        if parent is None:
            return False
        node = parent.pop(idx)
        if promote_children and node.node_type == "folder" and node.children:
            for offset, child in enumerate(node.children):
                parent.insert(idx + offset, child)
        self.save()
        return True

    def iter_all_nodes(self) -> list[BinderNode]:
        items: list[BinderNode] = []

        def walk(nodes: list[BinderNode]) -> None:
            for node in nodes:
                items.append(node)
                if node.node_type == "folder":
                    walk(node.children)

        walk(self.draft)
        return items

    def flatten_draft_for_compile(self) -> list[tuple[int, str, Path | None]]:
        """Return ordered (depth, title, full_path_or_None_for_folder) entries."""
        output: list[tuple[int, str, Path | None]] = []

        def walk(nodes: list[BinderNode], depth: int) -> None:
            for node in nodes:
                if node.node_type == "folder":
                    output.append((depth, node.title, None))
                    walk(node.children, depth + 1)
                elif node.path:
                    full = self.resolve_node_path(node.path)
                    if full is not None and (
                        (full.exists() and full.is_file()) or is_icloud_evicted(full)
                    ):
                        output.append((depth, node.title, full))

        walk(self.draft, 1)
        return output

    def draft_paths(self) -> set[Path]:
        """Return resolved paths of all locally existing files in the Draft Binder."""
        return {
            p.resolve()
            for _, _, p in self.flatten_draft_for_compile()
            if p is not None and p.exists()
        }

    def draft_word_count(self, exclude_path: Path | None = None) -> int:
        """Sum word counts of all locally available Draft Binder scenes."""
        excluded = exclude_path.resolve() if exclude_path is not None else None
        total = 0
        for path in self.draft_paths():
            if excluded is not None and path == excluded:
                continue
            total += self.workspace.load_note(path).word_count
        return total

    def reference_sections(self) -> list[tuple[str, list[Path]]]:
        """Return non-draft reference sections (Characters, Timelines, Custom Kinds)."""
        sections: list[tuple[str, list[Path]]] = []
        draft_dir_resolved = self.workspace.draft_dir.resolve()
        for kind, directory in self.workspace.iter_note_dirs():
            if directory.resolve() == draft_dir_resolved:
                continue
            local_files = [
                p
                for p in sorted(directory.rglob("*.md"))
                if not p.is_symlink() and p.is_file()
            ]
            seen = {p.resolve() for p in local_files}
            evicted_files = [
                p for p in find_evicted_markdown(directory, recursive=True) if p.resolve() not in seen
            ]
            files = sorted(local_files + evicted_files, key=lambda p: p.name.lower())
            label = directory.name.replace("-", " ").replace("_", " ").title()
            sections.append((label, files))
        return sections
