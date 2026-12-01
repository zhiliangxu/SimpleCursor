# SimpleCursor

SimpleCursor is a small Python terminal coding assistant. Both versions take a
plain-English task, inspect the current directory, and ask before writing a file
or running a shell command.

| Implementation | Model access | Run instructions |
| --- | --- | --- |
| [OpenAI](./openai/) | GitHub Models or OpenAI; the Python code drives the agent loop | [Setup and examples](./openai/README.md) |
| [Microsoft Copilot SDK](./microsoft-copilot-sdk/) | The SDK drives the agent loop using your Copilot sign-in | [Setup and examples](./microsoft-copilot-sdk/README.md) |

Both CLIs support `--verbose`, `--auto-approve`, `--max-steps` and `--model`.
Each directory includes its own editable sample. Start in the directory you want
the assistant to work on, not necessarily the directory containing the script.
