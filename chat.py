"""Run a command-line chatbot that can inspect local files.

The chatbot supports manual commands and automatic model tool calls.
"""
import argparse
import json
import os
import shlex
from pathlib import Path

import git
from dotenv import load_dotenv
from groq import Groq

from tools.calculate import calculate
from tools.cat import cat
from tools.grep import grep
from tools.ls import ls
from tools.doctests import doctests
from tools.write_file import write_file
from tools.write_files import write_files
from tools.rm import rm


FUNCTIONS = {
    "calculate": calculate,
    "ls": ls,
    "cat": cat,
    "grep": grep,
    "doctests": doctests,
    "write_file": write_file,
    "write_files": write_files,
    "rm": rm,
}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "calculate",
            "description": "Evaluate a mathematical expression.",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {"type": "string"}
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ls",
            "description": "List files in a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cat",
            "description": "Read a local text file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep",
            "description": "Search files using a regular expression.",
            "parameters": {
                "type": "object",
                "properties": {
                    "regex": {"type": "string"},
                    "path": {"type": "string"},
                },
                "required": ["regex", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "doctests",
            "description": "Run verbose doctests and return the report.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },    
{
    "type": "function",
    "function": {
        "name": "write_file",
        "description": (
            "Write or patch one file, commit the change, "
            "and run doctests for Python files. "
            "Provide either contents or a unified diff."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "contents": {"type": "string"},
                "diff": {"type": "string"},
                "commit_message": {"type": "string"}
            },
            "required": ["path", "commit_message"]
        }
    }
},
        
{
    "type": "function",
    "function": {
        "name": "write_files",
        "description": (
            "Write or patch multiple files in one commit. "
            "Each entry must provide either contents or "
            "a unified diff. Run doctests for Python files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "contents": {"type": "string"},
                            "diff": {"type": "string"}
                        },
                        "required": ["path"]
                    }
                },
                "commit_message": {"type": "string"}
            },
            "required": ["files", "commit_message"]
        }
    }
},
    {
        "type": "function",
        "function": {
            "name": "rm",
            "description": "Delete matching files and commit the deletions.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
]


def get_client():
    """Create a Groq client only when an API request is needed.

    >>> from unittest.mock import patch
    >>> with patch("chat.load_dotenv"), patch("chat.Groq") as fake_groq:
    ...     with patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}):
    ...         _ = get_client()
    ...     fake_groq.assert_called_once_with(api_key="test-key")
    """
    load_dotenv(override=True)
    return Groq(api_key=os.environ.get("GROQ_API_KEY"))


def execute_tool(name, arguments):
    """Call a registered tool using named arguments.

    >>> execute_tool("calculate", {"expression": "2 + 3"})
    '5'
    >>> execute_tool("unknown", {})
    'Unknown tool'
    """
    if name not in FUNCTIONS:
        return "Unknown tool"

    try:
        return str(FUNCTIONS[name](**arguments))
    except (TypeError, ValueError, OSError, git.GitError) as error:
        return f"Tool error: {error}"


def llm(messages, temperature=1):
    """Send messages to Groq and return the model's text reply.

    >>> from unittest.mock import MagicMock, patch
    >>> fake_client = MagicMock()
    >>> fake_client.chat.completions.create.return_value.choices[0].message.content = "Hello!"
    >>> messages = [{"role": "user", "content": "Hi"}]
    >>> with patch("chat.get_client", return_value=fake_client):
    ...     llm(messages, temperature=0)
    'Hello!'
    >>> fake_client.chat.completions.create.call_args.kwargs["temperature"]
    0
    """
    client = get_client()

    completion = client.chat.completions.create(
        messages=messages,
        model="openai/gpt-oss-20b",
        temperature=temperature,
        timeout=30,
    )

    return completion.choices[0].message.content


class Chat:
    """Store a chatbot's conversation and execute file tools.

    The chatbot supports both direct slash commands and automatic
    tool requests from a language model.

    >>> bot = Chat(system="Be brief.")
    >>> bot.messages[0]["content"]
    'Be brief.'
    >>> bot.run_command("/calculate 2 + 3")
    '5'
    >>> bot.run_command("/unknown")
    'Unknown command'
    """

    def __init__(self, system="You are a helpful assistant and coding agent."):
        """Initialize the conversation with a system message."""
        self.messages = [
            {"role": "system", "content": system}
        ]
        self.debug = False

        if Path("AGENTS.md").is_file():
            self.messages.append({
                "role": "system",
                "content": "Repository instructions:\n" + cat("AGENTS.md"),
            })

    def send_message(self, message, temperature=0.8):
        """Send a message and run tools requested by the model.

        >>> from unittest.mock import MagicMock, patch
        >>> fake_client = MagicMock()
        >>> fake_reply = MagicMock()
        >>> fake_reply.content = "Ahoy!"
        >>> fake_reply.tool_calls = None
        >>> fake_client.chat.completions.create.return_value.choices[0].message = fake_reply
        >>> with patch("chat.get_client", return_value=fake_client):
        ...     bot = Chat()
        ...     bot.send_message("Hello", temperature=0)
        'Ahoy!'
        >>> [m["role"] for m in bot.messages]
        ['system', 'user', 'assistant']
        """
        self.messages.append({
            "role": "user",
            "content": message,
        })

        client = get_client()

        while True:
            completion = client.chat.completions.create(
                messages=self.messages,
                model="openai/gpt-oss-20b",
                temperature=temperature,
                tools=TOOLS,
                tool_choice="auto",
                timeout=30,
            )

            reply = completion.choices[0].message
            tool_calls = reply.tool_calls

            if not isinstance(tool_calls, (list, tuple)):
                tool_calls = []

            if tool_calls:
                self.messages.append({
                    "role": "assistant",
                    "content": reply.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.function.name,
                                "arguments": call.function.arguments,
                            },
                        }
                        for call in tool_calls
                    ],
                })

                for call in tool_calls:
                    name = call.function.name

                    try:
                        arguments = json.loads(
                            call.function.arguments
                        )

                        if not isinstance(arguments, dict):
                            raise ValueError("Expected an object")

                        result = execute_tool(name, arguments)

                    except (ValueError, TypeError) as error:
                        arguments = {}
                        result = f"Tool error: {error}"

                    if self.debug:
                        print(f"[DEBUG] {name}: {arguments}")

                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": str(result),
                    })

                continue

            content = reply.content or ""

            self.messages.append({
                "role": "assistant",
                "content": content,
            })

            return content

    def run_command(self, user_input):
        """Execute a slash command without an API request.

        >>> chat = Chat()
        >>> chat.run_command("/calculate 2 + 3")
        '5'
        >>> chat.run_command("/unknown")
        'Unknown command'
        >>> chat.run_command("/calculate 10 * 2")
        '20'
        """
        try:
            parts = shlex.split(user_input[1:])
        except ValueError:
            return "Invalid command"

        if not parts:
            return "Unknown command"

        command = parts[0]
        args = parts[1:]

        if command not in FUNCTIONS:
            return "Unknown command"

        if command == "calculate":
            arguments = {
                "expression": " ".join(args)
            }

        elif command == "ls":
            if len(args) > 1:
                return "Tool error: too many arguments"

            arguments = {
                "path": args[0] if args else "."
            }

        elif command == "cat":
            if len(args) != 1:
                return "Tool error: cat requires one path"

            arguments = {"path": args[0]}

        elif command == "grep":
            if len(args) != 2:
                return "Tool error: grep requires a regex and path"

            arguments = {
                "regex": args[0],
                "path": args[1],
            }

        elif command in ("doctests", "rm"):
            if len(args) != 1:
                return f"Tool error: {command} requires one path"
            arguments = {"path": args[0]}

        elif command == "write_file":
            if len(args) != 3:
                return "Tool error: write_file requires path, contents and commit_message"
            arguments = dict(zip(("path", "contents", "commit_message"), args))

        elif command == "write_files":
            if len(args) != 2:
                return "Tool error: write_files requires a JSON list and commit_message"
            try:
                files = json.loads(args[0])
            except ValueError:
                return "Tool error: invalid JSON"
            if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
                return "Tool error: expected a list of file objects"
            arguments = {"files": files, "commit_message": args[1]}

        result = execute_tool(command, arguments)

        if self.debug:
            print(f"[DEBUG] {command}: {arguments}")

        self.messages.append({
            "role": "user",
            "content": user_input,
        })

        self.messages.append({
            "role": "assistant",
            "content": f"Result of {user_input}:\n{result}",
        })

        return str(result)


def repl(chat=None, temperature=0.8):
    """Run the interactive chatbot until the user exits.

    >>> from unittest.mock import patch
    >>> from io import StringIO
    >>> from contextlib import redirect_stdout
    >>> bot = Chat()
    >>> output = StringIO()
    >>> with patch("builtins.input", side_effect=["/calculate 2 + 3", EOFError]), redirect_stdout(output):
    ...     repl(chat=bot, temperature=0)
    >>> "5" in output.getvalue()
    True
    >>> bot.messages[-1]["content"]
    'Result of /calculate 2 + 3:\\n5'
    """

    if chat is None:
        chat = Chat(
            system=(
                "You are a helpful assistant and coding agent. "
                "Preserve existing tests when editing files."
            )
        )

    try:
        while True:
            user_input = input("chat> ")

            if user_input.startswith("/"):
                print(chat.run_command(user_input))
            else:
                print(
                    chat.send_message(
                        user_input,
                        temperature=temperature,
                    )
                )

    except (KeyboardInterrupt, EOFError):
        print()


def check_repository():
    """Return whether the current directory is a Git working-tree root."""
    try:
        repo = git.Repo(".", search_parent_directories=True)
        if repo.bare or repo.working_tree_dir is None:
            print("Error: Not a Git working tree.")
            return False
        if Path.cwd().resolve() != Path(repo.working_tree_dir).resolve():
            print("Error: Run chat from the Git repository root.")
            return False
        return True
    except (git.InvalidGitRepositoryError, git.NoSuchPathError):
        print("Error: Not a Git repository.")
        return False


def main():
    """Run the chatbot with command-line arguments.

    Test one-shot mode without contacting Groq.

    >>> from unittest.mock import patch
    >>> from io import StringIO
    >>> from contextlib import redirect_stdout
    >>> output = StringIO()
    >>> with patch("chat.check_repository", return_value=True), patch("sys.argv", ["chat", "Hello"]), patch.object(Chat, "send_message", return_value="Ahoy!"), redirect_stdout(output):
    ...     main()
    >>> output.getvalue().strip()
    'Ahoy!'

    Test interactive debug mode without an API request.

    >>> with patch("chat.check_repository", return_value=True), patch("sys.argv", ["chat", "--debug"]), patch("chat.repl") as fake_repl:
    ...     main()
    ...     fake_repl.assert_called_once()
    ...     fake_repl.call_args.args[0].debug
    True
    """
    if not check_repository():
        return

    parser = argparse.ArgumentParser()
    parser.add_argument("message", nargs="?")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    chat = Chat()
    chat.debug = args.debug

    if args.message is not None:
        print(chat.send_message(args.message))
    else:
        repl(chat)


def _test_edit_roundtrip():
    """Test an actual edit with a fake model in a disposable Git repository.

    >>> _test_edit_roundtrip()
    """
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    original_directory = Path.cwd()
    with TemporaryDirectory() as directory:
        try:
            os.chdir(directory)
            repo = git.Repo.init(".")
            with repo.config_writer() as config:
                config.set_value("user", "name", "DocChat Test")
                config.set_value("user", "email", "test@example.invalid")
            Path("README.md").write_text("Test repository", encoding="utf-8")
            repo.index.add(["README.md"])
            repo.index.commit("Initial commit")
            initial = repo.head.commit.hexsha

            arguments = json.dumps({
                "path": "example.txt",
                "contents": "Hello from the agent",
                "commit_message": "Create example file",
            })
            request = SimpleNamespace(
                content=None,
                tool_calls=[SimpleNamespace(
                    id="call_write_1",
                    function=SimpleNamespace(name="write_file", arguments=arguments),
                )],
            )
            final = SimpleNamespace(content="Done", tool_calls=None)
            client = MagicMock()
            client.chat.completions.create.side_effect = [
                SimpleNamespace(choices=[SimpleNamespace(message=request)]),
                SimpleNamespace(choices=[SimpleNamespace(message=final)]),
            ]
            with patch("chat.get_client", return_value=client):
                bot = Chat()
                assert bot.send_message("Create example.txt") == "Done"
            assert Path("example.txt").read_text(encoding="utf-8") == "Hello from the agent"
            assert repo.head.commit.message.strip() == "[docchat] Create example file"
            assert repo.head.commit.parents[0].hexsha == initial
            assert bot.messages[-3]["role"] == "assistant"
            assert bot.messages[-2]["role"] == "tool"
            assert bot.messages[-2]["tool_call_id"] == "call_write_1"
            assert bot.messages[-3]["tool_calls"][0]["id"] == "call_write_1"
            assert client.chat.completions.create.call_count == 2
            second_request = client.chat.completions.create.call_args_list[1].kwargs
            assert second_request["messages"][-2]["tool_call_id"] == "call_write_1"
        finally:
            os.chdir(original_directory)


if __name__ == "__main__":
    main()
