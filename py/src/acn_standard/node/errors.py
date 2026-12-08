"""Errors a node raises, each carrying the HTTP status it maps to."""

from __future__ import annotations


class NodeError(Exception):
    status = 400

    def __init__(
        self, detail: str, *, status: int | None = None, code: str | None = None
    ):
        super().__init__(detail)
        self.detail = detail
        if status is not None:
            self.status = status
        self.code = code or f"acn.http.{self.status}"


class Unauthenticated(NodeError):
    status = 401


class Forbidden(NodeError):
    status = 403


class NotFound(NodeError):
    status = 404


class Conflict(NodeError):
    status = 409


class Invalid(NodeError):
    status = 422


class Unavailable(NodeError):
    """Transient: the caller should retry the identical request."""

    status = 503
