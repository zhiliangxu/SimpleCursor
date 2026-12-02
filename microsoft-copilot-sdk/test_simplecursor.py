import asyncio
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from copilot import CopilotClient, CopilotSession
from copilot.rpc import PermissionDecisionApproveOnce, PermissionDecisionReject
from copilot.session import PreToolUseHookOutput
from copilot.session_events import PermissionRequestRead, SessionEvent, session_event_from_dict

from simplecursor import run_agent

fixed = import_module("simplecursor-builtin-tools")


def event(kind: str, **data: object) -> SessionEvent:
    return session_event_from_dict({
        "type": kind, "data": data, "id": str(uuid4()), "parentId": None,
        "timestamp": "2026-01-01T00:00:00Z",
    })


class HarnessAgentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.client = MagicMock(spec=CopilotClient)
        self.client.__aenter__.return_value = self.client
        self.client.get_auth_status.return_value = SimpleNamespace(is_authenticated=True)
        self.session = MagicMock(spec=CopilotSession)
        self.session.__aenter__.return_value = self.session
        self.client.create_session.return_value = self.session
        self.enterContext(patch("simplecursor.CopilotClient", return_value=self.client))

    async def test_permission_requests_and_final_reply(self) -> None:
        async def send(task: str, *, timeout: float) -> SessionEvent:
            confirm = self.client.create_session.call_args.kwargs["permissions"]["on_request"]
            request = PermissionRequestRead(path="demo.txt", intention="Read the sample")
            for expected in (PermissionDecisionReject, PermissionDecisionApproveOnce, PermissionDecisionReject):
                self.assertIsInstance(await confirm(request, {"session_id": "test"}), expected)
            return event("assistant.message", messageId="1", content="Read the sample.")

        self.session.send_and_wait.side_effect = send
        with patch("builtins.input", side_effect=["no", "y", EOFError]), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(await run_agent("Read demo.txt"), "Read the sample.")
        self.assertIn("demo.txt", output.getvalue())
        self.session.send_and_wait.assert_awaited_once()

    async def test_missing_final_response_is_not_success(self) -> None:
        self.session.send_and_wait.return_value = None
        with self.assertRaisesRegex(RuntimeError, "without a text response"):
            await run_agent("Read the sample")

class ToolGuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp, "workspace")
        self.root.mkdir()
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    async def check(
        self, name: str, args: dict[str, object], *, auto: bool = False
    ) -> PreToolUseHookOutput:
        guard = fixed.tool_guard(self.root, auto, lambda: False)
        return await guard({
            "toolName": name, "toolArgs": args, "workingDirectory": str(self.root),
            "sessionId": "test", "timestamp": datetime.now(timezone.utc),
        }, {})

    async def test_each_mutation_needs_explicit_approval(self) -> None:
        with patch("builtins.input", side_effect=["y", "yes", EOFError]) as prompt:
            create = await self.check("create", {"path": "a.txt", "file_text": "preview"})
            edit = await self.check("edit", {"path": "a.txt", "old_str": "a", "new_str": "b"})
            command = await self.check(fixed.SHELL_TOOL, {"command": "echo test"})
        self.assertEqual(create["permissionDecision"], "allow")
        self.assertEqual(create["modifiedArgs"]["path"], str(self.root / "a.txt"))
        for result in (edit, command):
            self.assertEqual(result["permissionDecision"], "deny")
            self.assertEqual(result["permissionDecisionReason"], "user denied this action")
        self.assertEqual(prompt.call_count, 3)
        self.assertIn('"file_text": "preview"', self.output.getvalue())
        self.assertIn('"command": "echo test"', self.output.getvalue())

    async def test_reads_and_auto_approved_commands_do_not_prompt(self) -> None:
        with patch("builtins.input", side_effect=AssertionError("unexpected prompt")):
            view = await self.check("view", {"path": "."})
            grep = await self.check("grep", {"pattern": "hi"})
            command = await self.check(fixed.SHELL_TOOL, {"command": "echo test"}, auto=True)
        self.assertEqual(view["modifiedArgs"]["path"], str(self.root))
        self.assertEqual(grep["modifiedArgs"], {"pattern": "hi", "paths": [str(self.root)]})
        self.assertEqual(command["permissionDecision"], "allow")

    async def test_auto_approval_does_not_expand_tool_or_workspace_access(self) -> None:
        for name, args in (
            ("view", {"path": ".."}),
            ("grep", {"pattern": "text", "paths": [".", ".."]}),
            ("edit", {"path": str(self.root.parent / "outside.txt")}),
            ("apply_patch", {"patch": "unlisted"}),
            (fixed.SHELL_TOOL, {"command": "echo test", "detach": True}),
        ):
            with self.subTest(tool=name):
                result = await self.check(name, args, auto=True)
                self.assertEqual(result["permissionDecision"], "deny")

    async def test_file_tool_cannot_follow_external_symlink(self) -> None:
        outside = self.root.parent / "outside.txt"
        outside.write_text("external", encoding="utf-8")
        try:
            (self.root / "link").symlink_to(outside)
        except PermissionError:
            self.skipTest("Creating symlinks is not permitted on this host")
        result = await self.check("create", {"path": "link"}, auto=True)
        self.assertEqual(result["permissionDecision"], "deny")
        self.assertIn("path escapes working directory", result["permissionDecisionReason"])


class NativeToolSetTests(unittest.IsolatedAsyncioTestCase):
    async def test_refuses_missing_or_additional_model_tools(self) -> None:
        session = MagicMock(spec=CopilotSession)
        api = session.rpc.tools
        api.initialize_and_validate = AsyncMock()
        for names in (["view", "rg", fixed.SHELL_TOOL], [*fixed.BUILTIN_TOOLS, "web_fetch"]):
            with self.subTest(names=names):
                api.get_current_metadata = AsyncMock(return_value=SimpleNamespace(
                    tools=[SimpleNamespace(name=name) for name in names]
                ))
                with self.assertRaisesRegex(RuntimeError, "test-model.*Select a compatible model"):
                    await fixed.require_builtin_tools(session, "test-model")


class TurnLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_last_allowed_turn_can_finish_or_request_tools(self) -> None:
        for final_answer in (False, True):
            with self.subTest(final_answer=final_answer):
                session = MagicMock(spec=CopilotSession)
                requests = [{"toolCallId": str(n), "name": "view"} for n in (1, 2)]

                async def send(task: str, *, timeout: float) -> SessionEvent:
                    observe = session.on.call_args.args[0]
                    for turn in ("1", "2"):
                        observe(event("assistant.turn_start", turnId=turn))
                        calls = [] if turn == "2" and final_answer else requests
                        message = event("assistant.message", messageId=turn, content="done", toolRequests=calls)
                        observe(message)
                        observe(event("assistant.turn_end", turnId=turn))
                    if not final_answer:
                        await asyncio.Event().wait()  # The host must interrupt this SDK wait.
                    return message

                session.send_and_wait.side_effect = send
                with redirect_stdout(io.StringIO()) as output:
                    await asyncio.wait_for(fixed.TurnTrace(2, False).run(session, "test"), timeout=2)
                lines = output.getvalue().splitlines()
                self.assertEqual(lines[:2], ["Step 1", "Step 2"])
                if final_answer:
                    session.abort.assert_not_awaited()
                    self.assertEqual(lines[2:], ["Final summary:", "done"])
                else:
                    session.abort.assert_awaited_once()
                    self.assertEqual(lines[2:], ["Stopped after reaching max steps (2)."])


if __name__ == "__main__":
    unittest.main()
