"""Project switching, external folder/Git repo onboarding, and default storage mixin."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from textual.css.query import NoMatches

from rocin.core import (
    Binder,
    create_demo_project,
    create_project,
    describe_storage_root,
    get_workspace,
    init_external_project,
    is_rocin_project_dir,
    link_external_project,
    list_linked_projects,
    list_projects,
    load_config,
    set_storage_root,
)
from rocin.tui.editor import RocinEditor
from rocin.tui.modals import ConfirmModal, ProjectModal, PromptModal, StorageModal, WelcomeModal

if TYPE_CHECKING:
    from rocin.tui.controllers.protocol import RocinAppProtocol

    _MixinBase = RocinAppProtocol
else:
    _MixinBase = object


class ProjectControllerMixin(_MixinBase):
    """Mixin managing workspace switching, onboarding welcome flow, and storage root selection."""

    def _should_show_welcome(self) -> bool:
        if self._explicit_project:
            return False
        if self.config.get("onboarded", False):
            return False
        if self.workspace.is_external or self.workspace.project is not None:
            return False
        if list_projects(self.workspace.root_dir) or list_linked_projects(self.workspace.root_dir):
            return False
        if self.workspace.iter_notes():
            return False
        return True

    def _switch_to_project(
        self,
        proj: str | None = None,
        message: str | None = None,
        base_dir: Path | None = None,
        root_dir: Path | None = None,
        force: bool = False,
    ) -> None:
        # Flush dirty editors against the *current* workspace before switching roots,
        # aborting if any dirty buffer has an unresolved conflict or save error.
        if self.is_mounted and not force and not self._flush_dirty_editors():
            return
        self._stop_preview_timer()
        if self.is_mounted:
            for ed_id in ("#main-editor", "#reference-editor"):
                try:
                    self.query_one(ed_id, RocinEditor).clear_document()
                except NoMatches:
                    pass
            self._update_scratchpad_cache(None)
        self._selected_binder_node_id = None
        self._selected_binder_path = None

        effective_root = root_dir if root_dir is not None else self.workspace.root_dir
        self.workspace = get_workspace(project=proj, root_dir=effective_root, base_dir=base_dir)
        self.workspace.init()
        self.binder = Binder(self.workspace)
        self._refresh_workspace_caches()
        self._refresh_theme_registry()
        self._apply_theme()
        self._save_preferences()
        self._rebuild_binder_tree()
        self._open_initial_document()
        self._capture_session_baseline()
        self._refresh_chrome()
        self._refresh_preview_pane()
        self.query_one("#main-editor", RocinEditor).focus()
        self._set_message(message or f"Switched workspace to '{self.workspace.name}'")

    def _open_or_init_external_folder(self, raw_path: str | None = None) -> None:
        def handle_path(chosen: str | None) -> None:
            if not chosen or not chosen.strip():
                self.query_one("#main-editor", RocinEditor).focus()
                return
            candidate = Path(chosen.strip()).expanduser()
            if candidate.is_symlink():
                self._set_message(f"Refusing to open symlinked folder: {candidate}")
                return
            if candidate.exists() and not candidate.is_dir():
                self._set_message(f"Not a directory: {candidate}")
                return
            try:
                resolved = candidate.resolve()
            except OSError as exc:
                self._set_message(f"Invalid path: {exc}")
                return

            if resolved.is_dir() and is_rocin_project_dir(resolved):
                try:
                    link_external_project(resolved, root_dir=self.workspace.root_dir)
                except (ValueError, OSError) as exc:
                    self._set_message(f"Could not link folder: {exc}")
                    return
                self.config["onboarded"] = True
                self._switch_to_project(
                    base_dir=resolved,
                    message=f"Opened folder '{resolved.name}' ({resolved})",
                )
                return

            def finish_init(add_gitignore: bool) -> None:
                try:
                    ws, added = init_external_project(
                        resolved,
                        root_dir=self.workspace.root_dir,
                        add_gitignore=add_gitignore,
                    )
                except (ValueError, OSError) as exc:
                    self._set_message(f"Could not initialize folder: {exc}")
                    return
                self.config["onboarded"] = True
                extra = f" · updated .gitignore ({', '.join(added)})" if added else ""
                self._switch_to_project(
                    base_dir=ws.base_dir,
                    message=f"Initialized '{ws.name}' at {ws.base_dir}{extra}",
                )

            def on_confirm_init(confirmed: bool | None) -> None:
                if not confirmed:
                    self.query_one("#main-editor", RocinEditor).focus()
                    self._set_message("Folder initialization cancelled.")
                    return
                if (resolved / ".git").exists():
                    self.push_screen(
                        ConfirmModal(
                            "Git Repository Detected",
                            (
                                f"'{resolved.name}' is a Git repository.\n\n"
                                "Add Rocin's generated folders (exports/ and .trash/) to .gitignore?\n"
                                "Your prose, YAML frontmatter, and binder.yaml stay tracked in Git."
                            ),
                        ),
                        lambda ans: finish_init(bool(ans)),
                    )
                else:
                    finish_init(False)

            self.push_screen(
                ConfirmModal(
                    "Initialize Rocin Project?",
                    (
                        f"'{resolved}' does not have a binder.yaml yet.\n\n"
                        "Initialize it as a Rocin project (adds draft/, characters/, timelines/, "
                        "binder.yaml, and scratchpad.md)?"
                    ),
                ),
                on_confirm_init,
            )

        if raw_path is not None:
            handle_path(raw_path)
            return
        self.push_screen(
            PromptModal(
                "Open Folder / Git Repo",
                placeholder="e.g. ~/repos/my-novel or .",
                field_label="Directory path (local folder or cloned Git repository)",
            ),
            handle_path,
        )

    def _open_storage_modal(self) -> None:
        def apply_mode(mode: str, custom_path: str | None = None) -> None:
            try:
                new_root = set_storage_root(mode, custom_path=custom_path)
            except ValueError as exc:
                self._set_message(f"Storage update failed: {exc}")
                return
            self.config = load_config(new_root)
            self._switch_to_project(
                proj=None,
                root_dir=new_root,
                message=f"Default storage set to {describe_storage_root(new_root)}",
            )

        def on_pick(mode: str | None) -> None:
            if not mode:
                return
            if mode == "custom":
                self.push_screen(
                    PromptModal(
                        "Custom Default Storage Folder",
                        placeholder="e.g. ~/Writing/Rocin",
                        field_label="Folder where new managed projects & config live",
                    ),
                    lambda raw: apply_mode("custom", raw.strip()) if raw and raw.strip() else None,
                )
                return
            apply_mode(mode)

        self.push_screen(StorageModal(), on_pick)

    def _open_welcome_modal(self) -> None:
        def on_choice(choice: str | None) -> None:
            self.config["onboarded"] = True
            if choice == "demo":
                ws, _ = create_demo_project(root_dir=self.workspace.root_dir)
                self._switch_to_project(
                    ws.project,
                    message="Opened Don Quixote example project ('la-mancha') · Ctrl-K P starts your own project",
                )
                return
            if choice == "new_project":
                def on_name(name: str | None) -> None:
                    if not name or not name.strip():
                        self._save_preferences()
                        self.query_one("#main-editor", RocinEditor).focus()
                        self._set_message("Ready. Press Ctrl-K P to create a project or Ctrl-K N for a new note.")
                        return
                    try:
                        ws = create_project(name.strip(), root_dir=self.workspace.root_dir)
                    except (ValueError, FileExistsError) as exc:
                        self._save_preferences()
                        self._set_message(f"Could not create project: {exc} (press Ctrl-K P to retry)")
                        return
                    self._switch_to_project(
                        ws.project,
                        message=f"Created project '{ws.project}' · Press Ctrl-K N to create your first scene",
                    )

                self.push_screen(
                    PromptModal(
                        "Create New Project",
                        placeholder="e.g. my-novel",
                        field_label="Project slug (lowercase letters, digits, hyphens)",
                    ),
                    on_name,
                )
                return
            if choice == "open_folder":
                self._open_or_init_external_folder()
                return
            self._save_preferences()
            self.query_one("#main-editor", RocinEditor).focus()
            self._set_message("Ready. Press Ctrl-K N for a new note, Ctrl-K P for projects, or Ctrl-J for help.")

        self.push_screen(WelcomeModal(), on_choice)

    def cmd_project_dialog(self) -> None:
        self._autosave_tick()

        def on_done(result: Any) -> None:
            if not result:
                return
            if isinstance(result, str):
                proj = None if result == "global" else result
                self._switch_to_project(proj)
                return
            if isinstance(result, dict):
                action = result.get("action")
                if action == "switch_managed":
                    self._switch_to_project(result.get("project"))
                elif action == "open_folder":
                    self._open_or_init_external_folder(result.get("path"))
                elif action == "storage":
                    self._open_storage_modal()

        self.push_screen(
            ProjectModal(
                self.workspace.project if not self.workspace.is_external else None,
                active_external_dir=self.workspace.external_path,
                root_dir=self.workspace.root_dir,
            ),
            on_done,
        )
