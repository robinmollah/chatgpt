import argparse
import asyncio
import os
import sys
from pathlib import Path

from chatgpt_agent.auth import OAuthBrowserAuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import JsonFileAuthStore, JsonFileSessionStore
from chatgpt_agent.tools import ToolRegistry
from chatgpt_agent.types import AgentConfig


def _default_config_dir() -> Path:
    return Path(os.environ.get("CHATGPT_AGENT_CONFIG_DIR", "~/.chatgpt-agent")).expanduser()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="chatgpt_agent CLI")
    parser.add_argument("prompt", nargs="*", help="Prompt text. If omitted, reads from stdin.")
    parser.add_argument("-s", "--session-id", default="chatgpt-cli", help="Session identifier for history continuity.")
    parser.add_argument("-c", "--continue-session", action="store_true", help="Continue previous session context.")
    parser.add_argument("--no-history", action="store_true", help="Disable history persistence for this run.")
    parser.add_argument("--model", default=os.environ.get("CHATGPT_AGENT_MODEL", "gpt-5.3-codex"), help="Model name.")
    parser.add_argument(
        "--api-url",
        default=os.environ.get("CHATGPT_AGENT_API_URL", "https://chatgpt.com/backend-api/codex/responses"),
        help="Responses API URL.",
    )
    parser.add_argument(
        "--redirect-uri",
        default=os.environ.get("CHATGPT_AGENT_REDIRECT_URI", "http://localhost:1455/auth/callback"),
        help="OAuth redirect URI.",
    )
    parser.add_argument(
        "--callback-host",
        default=os.environ.get("CHATGPT_AGENT_CALLBACK_HOST", "127.0.0.1"),
        help="OAuth callback bind host.",
    )
    parser.add_argument(
        "--callback-port",
        type=int,
        default=int(os.environ.get("CHATGPT_AGENT_CALLBACK_PORT", "1455")),
        help="OAuth callback bind port.",
    )
    parser.add_argument(
        "--client-id",
        default=os.environ.get("CHATGPT_AGENT_CLIENT_ID", "app_EMoamEEZ73f0CkXaXp7hrann"),
        help="OAuth client id.",
    )
    parser.add_argument(
        "--auth-url",
        default=os.environ.get("CHATGPT_AGENT_AUTH_URL", "https://auth.openai.com/oauth/authorize"),
        help="OAuth authorize URL.",
    )
    parser.add_argument(
        "--token-url",
        default=os.environ.get("CHATGPT_AGENT_TOKEN_URL", "https://auth.openai.com/oauth/token"),
        help="OAuth token URL.",
    )
    return parser


async def _run(args: argparse.Namespace) -> int:
    prompt = " ".join(args.prompt).strip()
    if not prompt and not sys.stdin.isatty():
        prompt = sys.stdin.read().strip()
    if not prompt:
        print("Error: prompt is required. Pass text argument or pipe from stdin.", file=sys.stderr)
        return 2

    config_dir = _default_config_dir()
    auth_store = JsonFileAuthStore(str(config_dir / "auth.json"))
    session_store = JsonFileSessionStore(str(config_dir / "sessions.json"))

    auth_provider = OAuthBrowserAuthProvider(
        client_id=args.client_id,
        auth_url=args.auth_url,
        token_url=args.token_url,
        redirect_uri=args.redirect_uri,
        callback_host=args.callback_host,
        callback_port=args.callback_port,
        auth_store=auth_store,
    )

    agent = ChatAgent(
        config=AgentConfig(model=args.model, api_url=args.api_url),
        auth_provider=auth_provider,
        session_store=session_store,
        tool_registry=ToolRegistry(),
    )

    try:
        response = await agent.complete(
            prompt=prompt,
            session_id=args.session_id,
            continue_session=args.continue_session,
            disable_history=args.no_history,
        )
        print(response.text)
        return 0
    except Exception as exc:
        print(f"Application error: {exc}", file=sys.stderr)
        return 1


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
