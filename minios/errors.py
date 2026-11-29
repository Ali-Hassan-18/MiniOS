"""Error types and structured command results for MiniOS (C6)."""

from __future__ import annotations

from dataclasses import dataclass


class MiniOSError(Exception):
    """Structured exception raised for recoverable MiniOS errors."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"ERR {code}: {message}")

    def format(self) -> str:
        """Return the C6-formatted error line."""
        return f"ERR {self.code}: {self.message}"


@dataclass
class CommandResult:
    """Structured command outcome so the MiniOS shell never crashes (C6)."""

    success: bool
    output: str = ""
    error_code: str = ""
    error_msg: str = ""

    @classmethod
    def ok(cls, output: str = "") -> CommandResult:
        """Create a successful command result."""
        return cls(success=True, output=output)

    @classmethod
    def error(cls, code: str, msg: str) -> CommandResult:
        """Create a failed command result with an error code and message."""
        return cls(success=False, error_code=code, error_msg=msg)

    @classmethod
    def from_exception(cls, exc: MiniOSError) -> CommandResult:
        """Convert a MiniOSError into a failed CommandResult."""
        return cls(success=False, error_code=exc.code, error_msg=exc.message)

    def format(self) -> str:
        """Format output on success or 'ERR <code>: <message>' on failure."""
        if self.success:
            return self.output
        return f"ERR {self.error_code}: {self.error_msg}"
