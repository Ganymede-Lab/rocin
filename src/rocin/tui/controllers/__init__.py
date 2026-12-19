"""Modular controller mixins for RocinApp."""

from rocin.tui.controllers.binder_commands import BinderCommandsMixin
from rocin.tui.controllers.documents import DocumentControllerMixin
from rocin.tui.controllers.projects import ProjectControllerMixin
from rocin.tui.controllers.view_commands import ViewCommandsMixin

__all__ = [
    "BinderCommandsMixin",
    "DocumentControllerMixin",
    "ProjectControllerMixin",
    "ViewCommandsMixin",
]
