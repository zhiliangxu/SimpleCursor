# SimpleCursor with the Microsoft Copilot SDK

This version uses the [Microsoft Copilot SDK for Python](https://github.com/microsoft/copilot-sdk/tree/main/python).
The SDK manages the conversation and model/tool loop. SimpleCursor supplies five
local tools: `list_dir`, `read_file`, `search`, `write_file`, and `run_command`.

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
python simplecursor.py "<task>" [--verbose] [--auto-approve] [--max-steps N] [--model MODEL]
```

- Every model turn prints `Step N`, and tool names and arguments appear before execution.
- `--verbose` also shows the SimpleCursor prompt, messages, and tool results.
- `--max-steps N` caps model turns, not individual tool calls (default: 15).
- `--model MODEL` selects a model available to your Copilot account. Omit it for the SDK default.
- Read, list, search and write paths are relative to the **current working directory**.
  Writes and commands require an explicit `y`; any other answer denies that call.
  `--auto-approve` skips those prompts. Commands run in a real shell with your
  account's permissions, **not** in a sandbox; use automatic approval only in a
  trusted workspace.

Run the offline tool and turn-limit tests from this directory with `python -m unittest`.
