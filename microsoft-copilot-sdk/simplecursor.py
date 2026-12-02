import argparse
import asyncio
import json

from copilot import (
    CopilotClient, JsonRpcError, PermissionHandler, PermissionRequest, PermissionRequestResult,
)
from copilot.rpc import PermissionDecisionApproveOnce, PermissionDecisionReject
from copilot.session import PermissionInvocation
from copilot.session_events import AssistantMessageData

SYSTEM_PROMPT = (
    "You are SimpleCursor, a terminal coding assistant. Inspect the relevant files "
    "before editing, make the smallest change that solves the task, and respect "
    "permission denials. Verify the result and summarize what you did."
)


async def run_agent(task: str, *, model: str | None = None, auto_approve: bool = False) -> str:
    prompt_lock = asyncio.Lock()

    async def confirm(request: PermissionRequest, _: PermissionInvocation) -> PermissionRequestResult:
        async with prompt_lock:
            print(f"Copilot requests permission:\n{json.dumps(request.to_dict(), indent=2)}", flush=True)
            try:
                answer = await asyncio.to_thread(input, "Allow once? [y/N] ")
            except EOFError:
                return PermissionDecisionReject(feedback="No input available to approve this action.")
            if answer.strip().lower() == "y":
                return PermissionDecisionApproveOnce()
            return PermissionDecisionReject(feedback="User denied this action.")

    async with CopilotClient(mode="coding-agent") as client:
        if not (await client.get_auth_status()).is_authenticated:
            raise RuntimeError("Not signed in. Run copilot login, then retry.")
        async with await client.create_session(
            model=model,
            system_message={"mode": "append", "content": SYSTEM_PROMPT},
            permissions={"on_request": PermissionHandler.approve_all if auto_approve else confirm},
        ) as session:
            reply = await session.send_and_wait(task, timeout=float("inf"))

    if (reply is None or not isinstance(reply.data, AssistantMessageData)
            or reply.data.tool_requests or not reply.data.content.strip()):
        raise RuntimeError("Copilot finished without a text response.")
    return reply.data.content.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="SimpleCursor using the Copilot coding agent")
    parser.add_argument("task", help="Task in plain English")
    parser.add_argument("--model", help="Override the default Copilot model")
    parser.add_argument("--auto-approve", action="store_true", help="Approve SDK permission requests without asking")
    args = parser.parse_args()
    try:
        print(asyncio.run(run_agent(args.task, model=args.model, auto_approve=args.auto_approve)))
    except (OSError, RuntimeError, JsonRpcError) as exc:
        raise SystemExit(f"SimpleCursor: {exc}") from None


if __name__ == "__main__":
    main()
