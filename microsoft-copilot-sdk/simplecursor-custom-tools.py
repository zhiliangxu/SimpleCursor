from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from copilot import CopilotClient, CopilotSession, JsonRpcError, Tool, ToolInvocation, ToolResult
from copilot.rpc import PermissionDecisionReject
from copilot.session_events import (
    AssistantMessageData,
    AssistantTurnEndData,
    AssistantTurnStartData,
    SessionEvent,
)

MAX_FILE_CHARS = 4096
MAX_SEARCH_MATCHES = 200
SYSTEM_PROMPT = (
    "You are SimpleCursor, a terminal coding assistant. Work one step at a time. "
    "Use list_dir, search and read_file to gather context before editing; never guess "
    "file contents. Propose only one write_file or run_command at a time. Respect "
    "denials; do not use another tool to perform a denied action. Verify your work, "
    "then stop calling tools and give a plain-text summary."
)


def truncate(text: str, limit: int = MAX_FILE_CHARS) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n...[truncated to {limit} chars]"


def approved(name: str, args: dict[str, str]) -> bool:
    if name == "write_file":
        preview = json.dumps(truncate(args["content"], 300))
        print(f"write_file target={json.dumps(args['path'])}\npreview: {preview}")
    else:
        print(f"run_command command={json.dumps(args['command'])}")
    try:
        return input("approve? [y/N] ").strip().lower() == "y"
    except EOFError:
        return False


def build_tools(
    root: Path, *, auto_approve: bool, verbose: bool, stopped: Callable[[], bool]
) -> list[Tool]:
    root = root.resolve()
    lock = asyncio.Lock()

    def resolve(path: str) -> Path:
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"path escapes working directory: {path}")
        return target

    def read_file(path: str) -> str:
        with resolve(path).open(encoding="utf-8", errors="replace") as stream:
            return truncate(stream.read(MAX_FILE_CHARS + 1))

    def list_dir(path: str) -> str:
        entries = sorted(resolve(path).iterdir(), key=lambda entry: entry.name.casefold())
        names = [p.name + ("/" if p.is_dir() else "") for p in entries]
        return "\n".join(names) or "(empty directory)"

    def search(query: str, path: str = ".") -> str:
        if not query:
            raise ValueError("query cannot be empty")
        target = resolve(path)
        if not target.exists():
            raise FileNotFoundError(f"path not found: {path}")
        files = target.rglob("*") if target.is_dir() else (target,)
        needle = query.casefold()
        matches: list[str] = []
        for file in files:
            resolved = file.resolve()
            if not resolved.is_relative_to(root) or not resolved.is_file():
                continue
            with resolved.open(encoding="utf-8", errors="replace") as stream:
                for number, line in enumerate(stream, 1):
                    if needle in line.casefold():
                        text = truncate(line.rstrip("\r\n"))
                        matches.append(f"{file.relative_to(root)}:{number}: {text}")
                        if len(matches) == MAX_SEARCH_MATCHES:
                            return "\n".join(matches) + "\n...[search results truncated]"
        return "\n".join(matches) or "(no matches)"

    def write_file(path: str, content: str) -> str:
        target = resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote file: {target.relative_to(root)}"

    def run_command(command: str) -> str:
        # This is a real user-approved shell, not a sandbox.
        completed = subprocess.run(
            command, shell=True, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors="replace", timeout=60, check=True,
        )
        return truncate(f"exit_code=0\n{completed.stdout.strip() or '(no output)'}")

    def tool(
        action: Callable[..., str], description: str, required: tuple[str, ...],
        optional: tuple[str, ...] = (),
    ) -> Tool:
        name = action.__name__
        fields = (*required, *optional)

        async def invoke(call: ToolInvocation) -> ToolResult:
            async with lock:
                args = call.arguments
                print(f"Tool call: {name} args={json.dumps(args)}", flush=True)
                try:
                    if not isinstance(args, dict) or not (
                        set(required) <= args.keys() <= set(fields)
                        and all(isinstance(value, str) for value in args.values())
                    ):
                        raise ValueError(f"{name} expects string arguments {required}; optional: {optional}")
                    if stopped():
                        return ToolResult(text_result_for_llm="Run has stopped", result_type="denied")
                    needs_approval = name in {"write_file", "run_command"} and not auto_approve
                    allowed = not needs_approval or await asyncio.to_thread(approved, name, args)
                    if not allowed or stopped():
                        reason = "Run has stopped" if allowed else "user denied this action"
                        result = ToolResult(text_result_for_llm=reason, result_type="denied")
                    else:
                        result = ToolResult(text_result_for_llm=await asyncio.to_thread(action, **args))
                except subprocess.CalledProcessError as exc:
                    text = truncate(f"exit_code={exc.returncode}\n{exc.stdout.strip() or '(no output)'}")
                    result = ToolResult(text_result_for_llm=text, result_type="failure", error=text)
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                    text = f"ERROR: {exc}"
                    result = ToolResult(text_result_for_llm=text, result_type="failure", error=text)
                if verbose:
                    print(f"Tool result ({name}): {result.text_result_for_llm}", flush=True)
                return result

        return Tool(
            name=name, description=description, handler=invoke, defer="never",
            # Approval is checked at the point of execution, even if the CLI has saved grants.
            skip_permission=True,
            parameters={
                "type": "object", "properties": {key: {"type": "string"} for key in fields},
                "required": list(required), "additionalProperties": False,
            },
        )

    shell = "cmd.exe" if os.name == "nt" else "/bin/sh"
    return [
        tool(read_file, "Read a UTF-8 file in the working directory", ("path",)),
        tool(list_dir, "List a directory; use '.' for the working directory", ("path",)),
        tool(search, "Find case-insensitive text with file and line numbers; path defaults to '.'",
             ("query",), ("path",)),
        tool(write_file, "Create or replace a file with its full UTF-8 content", ("path", "content")),
        tool(run_command, f"Run a command in the working directory using {shell}", ("command",)),
    ]


class TurnTrace:
    def __init__(self, max_steps: int, verbose: bool) -> None:
        self.max_steps = max_steps
        self.verbose = verbose
        self.step = 0
        self.used_tools = False
        self.limit: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    def observe(self, event: SessionEvent) -> None:
        if event.agent_id or self.limit.done():
            return
        data = event.data
        if isinstance(data, AssistantTurnStartData):
            if self.step == self.max_steps:
                self.limit.set_result(None)
                return
            self.step += 1
            self.used_tools = False
            print(f"Step {self.step}", flush=True)
        elif isinstance(data, AssistantMessageData):
            if data.tool_requests:
                self.used_tools = True
            if self.verbose and (data.tool_requests or data.phase == "commentary"):
                requests = [{"name": t.name, "arguments": t.arguments} for t in data.tool_requests or []]
                print("Assistant message:", json.dumps({"content": data.content, "tool_calls": requests}))
        elif isinstance(data, AssistantTurnEndData) and self.step == self.max_steps and self.used_tools:
            self.limit.set_result(None)

    async def run(self, session: CopilotSession, task: str) -> None:
        if self.verbose:
            print(f"System prompt:\n{SYSTEM_PROMPT}\nUser message: {task}", flush=True)
        session.on(self.observe)
        # Bound the run by turns, not by time spent waiting for human approval.
        reply = asyncio.create_task(session.send_and_wait(task, timeout=float("inf")))
        try:
            await asyncio.wait((reply, self.limit), return_when=asyncio.FIRST_COMPLETED)
        finally:
            if not reply.done():
                reply.cancel()
                with suppress(asyncio.CancelledError):
                    await reply
        message = None if reply.cancelled() else reply.result()
        if self.limit.done():
            await session.abort()
            print(f"Stopped after reaching max steps ({self.max_steps}).")
            return
        if message is None or not isinstance(message.data, AssistantMessageData) or message.data.tool_requests:
            raise RuntimeError("Copilot stopped without a final response")
        print(f"Final summary:\n{message.data.content.strip() or '(no summary)'}")


async def agent_loop(
    task: str, *, model: str | None, max_steps: int, verbose: bool, auto_approve: bool
) -> None:
    root = Path.cwd()
    trace = TurnTrace(max_steps, verbose)
    tools = build_tools(root, auto_approve=auto_approve, verbose=verbose, stopped=trace.limit.done)
    async with CopilotClient(mode="coding-agent", github={"use_logged_in_user": True}) as client:
        if not (await client.get_auth_status()).is_authenticated:
            raise RuntimeError("Not signed in. Open the GitHub Copilot CLI, run /login, then retry.")
        async with await client.create_session(
            model=model,
            working_directory=str(root),
            system_message={"mode": "append", "content": SYSTEM_PROMPT},
            tools={
                "definitions": tools, "available_tools": [f"custom:{t.name}" for t in tools],
                "search": {"enabled": False},
            },
            permissions={
                "on_request": lambda req, ctx: PermissionDecisionReject(feedback="Not a SimpleCursor tool")
            },
            instructions={"skip_custom_instructions": True},
            hooks={"enable_repository_hooks": False},
            skills={"enabled": False},
        ) as session:
            await trace.run(session, task)


def main() -> None:
    parser = argparse.ArgumentParser(description="SimpleCursor using the Microsoft Copilot SDK")
    parser.add_argument("task", help="Task in plain English")
    parser.add_argument("--verbose", action="store_true", help="Show the system prompt, messages and tool results")
    parser.add_argument("--auto-approve", action="store_true", help="Skip write and shell approval prompts")
    parser.add_argument("--max-steps", type=int, default=15, help="Maximum model turns (default: 15)")
    parser.add_argument("--model", help="Override the default Copilot model")
    args = parser.parse_args()
    if args.max_steps < 1:
        parser.error("--max-steps must be >= 1")
    try:
        asyncio.run(agent_loop(args.task, model=args.model, max_steps=args.max_steps,
                               verbose=args.verbose, auto_approve=args.auto_approve))
    except (OSError, RuntimeError, JsonRpcError) as exc:
        raise SystemExit(f"SimpleCursor: {exc}") from None


if __name__ == "__main__":
    main()
