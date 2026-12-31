from dataclasses import dataclass, field
from .catalog import CATALOG


@dataclass
class Diagnostic:
    code: str
    message: str
    span: tuple = (0, 0)
    ids: list = field(default_factory=list)
    fixes: list = field(default_factory=list)   # {"title", "span", "newText"}
    expected: str | None = None                 # the reason given by an `expect`

    @property
    def severity(self):
        return "warning" if self.code.startswith("W_") else "error"

    def to_json(self, src):
        line = src.count("\n", 0, self.span[0]) + 1
        col = self.span[0] - (src.rfind("\n", 0, self.span[0]) + 1) + 1
        d = {"code": self.code, "severity": self.severity, "message": self.message,
             "line": line, "col": col, "span": list(self.span), "fix": CATALOG[self.code][1]}
        if self.ids:
            d["ids"] = self.ids
        if self.fixes:
            d["fixes"] = self.fixes
        if self.expected is not None:
            d["expected_reason"] = self.expected
        return d


class PieceError(Exception):
    def __init__(self, code, message, span=(0, 0), ids=(), fixes=()):
        super().__init__(message)
        self.diag = Diagnostic(code, message, tuple(span), list(ids), list(fixes))
