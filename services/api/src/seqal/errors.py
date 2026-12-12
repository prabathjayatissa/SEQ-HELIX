from __future__ import annotations


class Problem(Exception):
    """RFC 9457 problem document."""

    def __init__(self, status: int, code: str, title: str, detail: str = "", hint: str = ""):
        super().__init__(detail or title)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.hint = hint

    def to_dict(self, instance: str = "") -> dict:
        return {
            "type": f"https://seqal.dev/errors/{self.code.replace('.', '-')}",
            "title": self.title,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
            "hint": self.hint,
            "instance": instance,
        }


def not_found(what: str, ident: str) -> Problem:
    return Problem(404, "not_found", f"{what} not found", f"No {what.lower()} with id '{ident}' is visible to you.")


def bad_input(code: str, title: str, detail: str = "", hint: str = "") -> Problem:
    return Problem(422, code, title, detail, hint)


def quota(code: str, title: str, detail: str, hint: str = "") -> Problem:
    return Problem(422, code, title, detail, hint)
