"""Crash-proof interactive and scripted REPL shell for MiniOS (C6, C7)."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import TextIO

from minios.errors import CommandResult
from minios.kernel import MiniOSKernel


class MiniOSShell:
    """Interactive and scripted command shell backed by MiniOSKernel."""

    PROMPT = "minios> "

    def __init__(
        self,
        kernel: MiniOSKernel | None = None,
        input_stream: TextIO | None = None,
        output_stream: TextIO | None = None,
    ) -> None:
        self.kernel = kernel if kernel is not None else MiniOSKernel()
        self.input_stream = input_stream
        self.output_stream = output_stream

    def _out(self) -> TextIO:
        """Return configured output stream or sys.stdout."""
        return sys.stdout if self.output_stream is None else self.output_stream

    def _in(self) -> TextIO:
        """Return configured input stream or sys.stdin."""
        return sys.stdin if self.input_stream is None else self.input_stream

    def _write_result(self, result: CommandResult | None) -> None:
        """Write formatted CommandResult to output stream if non-empty."""
        if result is None:
            return
        text = result.format()
        if text:
            out = self._out()
            out.write(f"{text}\n")
            out.flush()

    def execute_line(self, line: str) -> CommandResult | None:
        """Parse one command line with shlex and execute it without ever crashing."""
        # Lecture 2 (Ch. 2): Command-Line Interpreter Parsing & Crash-Proof Error Handling (C6)
        try:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                return None
            try:
                tokens = shlex.split(stripped, comments=True)
            except ValueError as exc:
                return CommandResult.error("SYNTAX", f"Syntax error: {exc}")
            if not tokens:
                return None
            return self.kernel.execute(tokens)
        except Exception as exc:  # pragma: no cover - defensive crash-proof guard
            return CommandResult.error("INTERNAL", str(exc))

    def run_interactive(self) -> int:
        """Run the interactive REPL loop until 'exit' or EOF (Ctrl-D)."""
        # Lecture 2 (Ch. 2): Interactive Shell Read-Eval-Print Loop (REPL)
        out = self._out()
        inp = self._in()
        use_builtin_input = (
            self.input_stream is None
            and self.output_stream is None
            and bool(getattr(inp, "isatty", lambda: False)())
        )

        while not self.kernel.should_exit:
            try:
                if use_builtin_input:
                    line = input(self.PROMPT)
                else:
                    out.write(self.PROMPT)
                    out.flush()
                    line = inp.readline()
                    if line == "":
                        out.write("\n")
                        out.flush()
                        break
            except EOFError:
                out.write("\n")
                out.flush()
                break
            except KeyboardInterrupt:
                out.write("\n")
                out.flush()
                continue

            result = self.execute_line(line)
            self._write_result(result)
        return 0

    def run_script(self, filepath: str | Path) -> list[CommandResult]:
        """Execute a MiniOS command script ignoring blank lines and '#' comments."""
        # Lecture 2 (Ch. 2): Batch Script Execution in Command Interpreter
        path = Path(filepath)
        if not path.is_file():
            err = CommandResult.error(
                "FILE_NOT_FOUND", f"Script file not found: {filepath}"
            )
            self._write_result(err)
            return [err]

        try:
            content = path.read_text(encoding="utf-8")
        except OSError as exc:
            err = CommandResult.error("IO_ERROR", f"Unable to read script file: {exc}")
            self._write_result(err)
            return [err]

        results: list[CommandResult] = []
        for raw_line in content.splitlines():
            if self.kernel.should_exit:
                break
            res = self.execute_line(raw_line)
            if res is None:
                continue
            results.append(res)
            self._write_result(res)
        return results
