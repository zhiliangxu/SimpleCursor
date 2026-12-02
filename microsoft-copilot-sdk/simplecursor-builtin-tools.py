from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path

from copilot import CopilotClient, CopilotSession, JsonRpcError, ToolSet
from copilot.rpc import PermissionDecisionReject
from copilot.session import PreToolUseHookInput, PreToolUseHookOutput
from copilot.session_events import (
    AssistantMessageData,
    AssistantTurnEndData,
    AssistantTurnStartData,
    SessionEvent,
    ToolExecutionCompleteData,
)

SHELL_TOOL = "powershell" if os.name == "nt" else "bash"
BUILTIN_TOOLS = ("view", "grep", "create", "edit", SHELL_TOOL)
SYSTEM_PROMPT = (
    "You are SimpleCursor, a terminal coding assistant. Work one step at a time. "
    "Use view to inspect files and directories and grep to search before editing. "
    "Use create for new files and edit for existing files. "
    f"Use {SHELL_TOOL} for foreground commands. Propose one change or command at a time. "
    "Respect denials; do not use another tool to perform a denied action. "
    "Verify your work, then stop calling tools and give a plain-text summary."
)


def tool_guard(
    root: Path, auto_approve: bool, stopped: Callable[[], bool]
) -> Callable[[PreToolUseHookInput, dict[str, str]], Awaitable[PreToolUseHookOutput]]:
    prompt_lock = asyncio.Lock()

    def workspace_path(path: object) -> str:
        if not isinstance(path, str) or not path:
            raise ValueError("expected a nonempty workspace path")
        target = (root / Path(path).expanduser()).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"path escapes working directory: {path}")
        return str(target)

    def deny(reason: str) -> PreToolUseHookOutput:
        print(f"Denied: {reason}", flush=True)
        return {"permissionDecision": "deny", "permissionDecisionReason": reason}

    async def before(call: PreToolUseHookInput, _: dict[str, str]) -> PreToolUseHookOutput:
        name, args = call["toolName"], call["toolArgs"]
        async with prompt_lock:
            print(f"Tool call: {name} args={json.dumps(args)}", flush=True)
            if stopped():
                return deny("Run has stopped")
            if name not in BUILTIN_TOOLS or not isinstance(args, dict):
                return deny("Unexpected tool or arguments")
            try:
                if name == "grep":
                    paths = args.get("paths", ".")
                    if isinstance(paths, str):
                        paths = [paths]
                    if not isinstance(paths, list) or not paths:
                        return deny("grep expects a path or a nonempty list of paths")
                    args = {**args, "paths": [workspace_path(p) for p in paths]}
                elif name != SHELL_TOOL:
                    args = {**args, "path": workspace_path(args.get("path"))}
                elif args.get("detach") or args.get("mode", "sync") != "sync":
                    return deny("Only foreground shell commands are supported")
            except (OSError, RuntimeError, ValueError) as exc:
                return deny(str(exc))

            if name not in {"view", "grep"} and not auto_approve:
                try:
                    answer = await asyncio.to_thread(input, "approve? [y/N] ")
                except EOFError:
                    answer = ""
                if answer.strip().lower() != "y":
                    return deny("user denied this action")
                if stopped():
                    return deny("Run has stopped")
            return {"permissionDecision": "allow", "modifiedArgs": args}

    return before


async def require_builtin_tools(session: CopilotSession, model: str | None) -> None:
    # An allowlist filters the model's native tools; it cannot add missing ones.
    await session.rpc.tools.initialize_and_validate()
    metadata = await session.rpc.tools.get_current_metadata()
    actual = {tool.name for tool in metadata.tools}
    if actual != set(BUILTIN_TOOLS):
        raise RuntimeError(
            f"Model {model or '(SDK default)'} cannot offer the fixed built-in tool set. "
            f"Required: {', '.join(BUILTIN_TOOLS)}. Offered: {', '.join(sorted(actual)) or '(none)'}. "
            "Select a compatible model with --model."
        )


class TurnTrace:
    def __init__(self, max_steps: int, verbose: bool) -> None:
        self.max_steps = max_steps
        self.verbose = verbose
        self.step = 0
        self.used_tools = False
        self.tool_names: dict[str, str] = {}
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
                if self.verbose:
                    self.tool_names.update((t.tool_call_id, t.name) for t in data.tool_requests)
            if self.verbose and (data.tool_requests or data.phase == "commentary"):
                requests = [{"name": t.name, "arguments": t.arguments} for t in data.tool_requests or []]
                print("Assistant message:", json.dumps({"content": data.content, "tool_calls": requests}))
        elif isinstance(data, ToolExecutionCompleteData) and self.verbose:
            name = self.tool_names.pop(data.tool_call_id, data.tool_call_id)
            if data.error:
                text = data.error.message
            elif data.result:
                text = data.result.content
            else:
                text = "(no output)" if data.success else "(tool failed without details)"
            print(f"Tool result ({name}): {text}", flush=True)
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
    root = Path.cwd().resolve()
    trace = TurnTrace(max_steps, verbose)
    async with CopilotClient(mode="coding-agent", github={"use_logged_in_user": True}) as client:
        if not (await client.get_auth_status()).is_authenticated:
            raise RuntimeError("Not signed in. Open the GitHub Copilot CLI, run /login, then retry.")
        async with await client.create_session(
            model=model,
            working_directory=str(root),
            system_message={"mode": "append", "content": SYSTEM_PROMPT},
            tools={
                "available_tools": ToolSet().add_builtin(BUILTIN_TOOLS),
                "search": {"enabled": False},
            },
            permissions={
                "on_request": lambda req, ctx: PermissionDecisionReject(feedback="No additional permissions granted")
            },
            instructions={"skip_custom_instructions": True},
            hooks={
                "enable_repository_hooks": False,
                "handlers": {"on_pre_tool_use": tool_guard(root, auto_approve, trace.limit.done)},
            },
            skills={"enabled": False},
        ) as session:
            await require_builtin_tools(session, model)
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
