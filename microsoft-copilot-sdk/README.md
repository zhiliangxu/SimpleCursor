# SimpleCursor with the Microsoft Copilot SDK

The minimal example, [simplecursor.py](./simplecursor.py), opens a
[`coding-agent` session](https://github.com/microsoft/copilot-sdk/tree/v2.0.1/python),
appends `SYSTEM_PROMPT` to the SDK's instructions, and calls `send_and_wait` once
with the user's task. The Copilot runtime chooses the model's built-in tools,
executes them, feeds their results back to the model, and returns the final reply.
There is no tool registry or agent loop in the application.

## Setup and run

Use Python 3.11+ and a GitHub account with Copilot access. If you're already
signed in to the GitHub Copilot CLI, no token export or OpenAI key is needed.
Otherwise open `copilot` and use `/login`. The SDK handles credential lookup;
SimpleCursor never reads or prints the token.

From the repository root, in your Python environment:

```console
cd microsoft-copilot-sdk
python -m pip install -r requirements.txt
python simplecursor.py "Read sample/hello.py, add a greet(name) function, and run it to verify the greeting"
```

The SDK downloads its matching runtime on first use. To do this ahead of time,
run `python -m copilot download-runtime --in-process`.

## CLI

```text
python simplecursor.py "<task>" [--model MODEL] [--auto-approve]
```

Start in the directory you want to work on. Omit `--model` to use the SDK default.
When the runtime requests permission, the CLI shows the request and waits for
`y` to approve it once. Other answers and end-of-input deny it. This is not a
prompt before *every* tool call: the runtime decides which actions need approval.
`--auto-approve` uses the SDK's automatic approval handler; use it only in a
trusted workspace. The system prompt is guidance, not a filesystem sandbox.

## Compare the other examples

| Entry point | What the application controls |
| --- | --- |
| [simplecursor-builtin-tools.py](./simplecursor-builtin-tools.py) | Enforces a fixed set of native tools (`view`, `grep`, `create`, `edit`, and `powershell` or `bash`). Checks paths and asks before each change or command. Rejects models that substitute other tools. |
| [simplecursor-custom-tools.py](./simplecursor-custom-tools.py) | Implements its own read, list, search, write and shell tools, including approvals. |

These two examples also support `--verbose` for a per-turn trace and `--max-steps N`
for a hard turn limit. The minimal entry point leaves the loop to the runtime.
Run the offline tests for the examples from this directory with `python -m unittest`.
