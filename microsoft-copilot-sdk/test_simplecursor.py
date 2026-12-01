import asyncio
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

from copilot import CopilotSession, ToolInvocation, ToolResult
from copilot.session_events import SessionEvent, session_event_from_dict

from simplecursor import MAX_FILE_CHARS, MAX_SEARCH_MATCHES, TurnTrace, build_tools


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp, "workspace")
        self.root.mkdir()
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    def tools(self, auto_approve: bool = False):
        definitions = build_tools(self.root, auto_approve=auto_approve, verbose=True, stopped=lambda: False)
        return {tool.name: tool.handler for tool in definitions}

    async def test_denial_and_eof_have_no_side_effects(self) -> None:
        tools = self.tools()
        with patch("builtins.input", side_effect=["yes", EOFError]) as prompt:
            write = await tools["write_file"](ToolInvocation(arguments={"path": "a.txt", "content": "preview"}))
            command = await tools["run_command"](ToolInvocation(arguments={"command": "echo x > ran.txt"}))
        for result in (write, command):
            self.assertEqual(result.result_type, "denied")
            self.assertEqual(result.text_result_for_llm, "user denied this action")
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(prompt.call_count, 2)
        self.assertIn('preview: "preview"', self.output.getvalue())
        self.assertIn('command="echo x > ran.txt"', self.output.getvalue())

    async def test_workspace_tools_with_automatic_approval(self) -> None:
        tools = self.tools(auto_approve=True)

        async def call(name: str, **args: str) -> str:
            result: ToolResult = await tools[name](ToolInvocation(arguments=args))
            self.assertEqual(result.result_type, "success", result.text_result_for_llm)
            return result.text_result_for_llm

        with patch("builtins.input", side_effect=AssertionError("unexpected approval prompt")):
            content = "needle\n" * (MAX_SEARCH_MATCHES + 1) + "x" * MAX_FILE_CHARS
            await call("write_file", path="sub/demo.txt", content=content)
            self.assertEqual(await call("list_dir", path="."), "sub/")
            read = await call("read_file", path="sub/demo.txt")
            self.assertTrue(read.startswith(content[:MAX_FILE_CHARS] + "\n..."))
            matches = (await call("search", query="NEEDLE")).splitlines()
            self.assertEqual(len(matches), MAX_SEARCH_MATCHES + 1)
            self.assertEqual(matches[-2], f"{Path('sub', 'demo.txt')}:{MAX_SEARCH_MATCHES}: needle")
            self.assertEqual(await call("run_command", command="echo verified"), "exit_code=0\nverified")

    async def test_all_file_tools_reject_parent_paths(self) -> None:
        outside = self.root.parent / "outside.txt"
        outside.write_text("unchanged", encoding="utf-8")
        tools = self.tools(auto_approve=True)
        for name, args in (
            ("list_dir", {"path": ".."}),
            ("read_file", {"path": "../outside.txt"}),
            ("search", {"query": "unchanged", "path": ".."}),
            ("write_file", {"path": str(outside), "content": "changed"}),
        ):
            with self.subTest(tool=name):
                result = await tools[name](ToolInvocation(arguments=args))
                self.assertEqual(result.result_type, "failure")
                self.assertIn("path escapes working directory", result.text_result_for_llm)
        self.assertEqual(outside.read_text(encoding="utf-8"), "unchanged")

    async def test_recursive_search_does_not_read_through_an_external_link(self) -> None:
        outside = self.root.parent / "outside.txt"
        outside.write_text("external", encoding="utf-8")
        try:
            (self.root / "link").symlink_to(outside)
        except PermissionError:
            self.skipTest("Creating symlinks is not permitted on this host")
        tools = self.tools()
        result = await tools["search"](ToolInvocation(arguments={"query": "external"}))
        self.assertEqual(result.text_result_for_llm, "(no matches)")
        result = await tools["read_file"](ToolInvocation(arguments={"path": "link"}))
        self.assertEqual(result.result_type, "failure")


class TurnLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_last_allowed_turn_can_finish_or_request_tools(self) -> None:
        def event(kind: str, **data: object) -> SessionEvent:
            return session_event_from_dict({
                "type": kind, "data": data, "id": str(uuid4()), "parentId": None,
                "timestamp": "2026-01-01T00:00:00Z",
            })

        for final_answer in (False, True):
            with self.subTest(final_answer=final_answer):
                session = MagicMock(spec=CopilotSession)
                requests = [{"toolCallId": str(n), "name": "read_file"} for n in (1, 2)]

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
                    await asyncio.wait_for(TurnTrace(2, False).run(session, "test"), timeout=2)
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
