# SimpleCursor

SimpleCursor is a small Python terminal coding assistant. Give it a plain-English
task in the directory you want it to work on.

| Implementation | Model access | Run instructions |
| --- | --- | --- |
| [OpenAI](./openai/) | GitHub Models or OpenAI; the Python code drives the agent loop | [Setup and examples](./openai/README.md) |
| [Microsoft Copilot SDK](./microsoft-copilot-sdk/) | A system prompt and a single SDK call; the Copilot runtime drives the agent and runs tools using your Copilot sign-in | [Setup and examples](./microsoft-copilot-sdk/README.md) |

Both entry points support `--model` and `--auto-approve`. The SDK directory also
includes examples with explicit tool controls, per-turn tracing and step limits.
Each directory includes its own editable sample. Start in the directory you want
the assistant to work on, not necessarily the directory containing the script.
