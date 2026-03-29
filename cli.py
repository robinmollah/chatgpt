import argparse
import asyncio
import os
import sys
from pathlib import Path

from chatgpt_agent.auth import ApiKeyAuthProvider, OAuthBrowserAuthProvider
from chatgpt_agent.client import ChatAgent
from chatgpt_agent.storage import JsonFileAuthStore, JsonFileSessionStore
from chatgpt_agent.storage.base import AuthStore
from chatgpt_agent.tools import ToolRegistry
from chatgpt_agent.types import AgentConfig

OPENAI_RESPONSES_API_URL = "https://api.openai.com/v1/responses"
KIMI_RESPONSES_API_URL = "https://api.moonshot.cn/v1/responses"
CODEX_RESPONSES_API_URL = "https://chatgpt.com/backend-api/codex/responses"


def _default_config_dir() -> Path:
    return Path(os.environ.get("CHATGPT_AGENT_CONFIG_DIR", "~/.chatgpt-agent")).expanduser()


def _resolve_api_key(auth_mode: str, explicit_api_key: str | None) -> str:
    if explicit_api_key:
        return explicit_api_key.strip()

    if auth_mode == "openai":
        return (
            os.environ.get("CHATGPT_AGENT_OPENAI_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or os.environ.get("CHATGPT_AGENT_API_KEY")
            or ""
        ).strip()

    if auth_mode == "kimi":
        return (
            os.environ.get("CHATGPT_AGENT_KIMI_API_KEY")
            or os.environ.get("KIMI_API_KEY")
            or os.environ.get("MOONSHOT_API_KEY")
            or os.environ.get("CHATGPT_AGENT_API_KEY")
            or ""
        ).strip()

    return (os.environ.get("CHATGPT_AGENT_API_KEY") or "").strip()


def _resolve_api_url(auth_mode: str, explicit_api_url: str | None) -> str:
    if explicit_api_url:
        return explicit_api_url

    if auth_mode == "openai":
        return OPENAI_RESPONSES_API_URL
    if auth_mode == "kimi":
        return KIMI_RESPONSES_API_URL
    return CODEX_RESPONSES_API_URL


def _build_auth_provider(args: argparse.Namespace, auth_store: AuthStore):
    if args.auth_mode == "oauth":
        return OAuthBrowserAuthProvider(
            client_id=args.client_id,
            auth_url=args.auth_url,
            token_url=args.token_url,
            redirect_uri=args.redirect_uri,
            callback_host=args.callback_host,
            callback_port=args.callback_port,
            auth_store=auth_store,
        )

    api_key = _resolve_api_key(args.auth_mode, args.api_key)
    if not api_key:
        raise ValueError(f"API key is required for auth mode '{args.auth_mode}'.")
    return ApiKeyAuthProvider(api_key=api_key)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="chatgpt_agent CLI")
    parser.add_argument("prompt", nargs="*", help="Prompt text. If omitted, reads from stdin.")
    parser.add_argument("-s", "--session-id", default="chatgpt-cli", help="Session identifier for history continuity.")
    parser.add_argument("-c", "--continue-session", action="store_true", help="Continue previous session context.")
    parser.add_argument("--no-history", action="store_true", help="Disable history persistence for this run.")
    parser.add_argument("--model", default=os.environ.get("CHATGPT_AGENT_MODEL", "gpt-5.3-codex"), help="Model name.")
    parser.add_argument(
        "--auth-mode",
        choices=["oauth", "openai", "kimi"],
        default=os.environ.get("CHATGPT_AGENT_AUTH_MODE", "oauth"),
        help="Authentication mode. Use oauth for ChatGPT backend, openai/kimi for API-key auth.",
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("CHATGPT_AGENT_API_URL"),
        help="Responses API URL. If omitted, defaults per auth-mode.",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("CHATGPT_AGENT_API_KEY"),
        help="API key for openai/kimi auth modes. You can also use mode-specific env vars.",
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

    auth_provider = _build_auth_provider(args, auth_store)
    api_url = _resolve_api_url(args.auth_mode, args.api_url)

    agent = ChatAgent(
        config=AgentConfig(model=args.model, api_url=api_url),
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
