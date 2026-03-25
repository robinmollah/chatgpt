import sys
from pathlib import Path

# Add the 'src' directory to sys.path to allow running this script directly
current_file = Path(__file__).resolve()
src_root = current_file.parent.parent.parent
if str(src_root) not in sys.path:
    sys.path.insert(0, str(src_root))

import argparse
import asyncio
import base64
import hashlib
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from app.core.config import settings
from app.schemas.chatgpt import ChatCompletionResponse, ChatMessage, ContentItem

CONFIG_DIR = Path.home() / ".chatgpt-cli"
CREDS_FILE = CONFIG_DIR / "auth.json"
HISTORY_FILE = CONFIG_DIR / "history.json"


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urlparse(self.path).query
        params = parse_qs(query)
        if "code" in params:
            self.server.auth_code = params["code"][0]
            self.server.received_state = params.get("state", [None])[0]
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>Authentication successful!</h1><p>You can close this window now.</p>")
        else:
            self.send_response(400)
            self.end_headers()

    def log_message(self, format, *args):
        pass


from app.core.logging import logger


class OAuthManager:
    def __init__(self):
        self.client_id = settings.OPENAI_CODEX_CLIENT_ID
        self.auth_url = settings.OPENAI_CODEX_AUTH_URL
        self.token_url = settings.OPENAI_CODEX_TOKEN_URL
        self.redirect_uri = settings.OPENAI_CODEX_REDIRECT_URI

    def _generate_pkce(self):
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")
        return code_verifier, code_challenge

    async def login(self) -> Dict[str, Any]:
        code_verifier, code_challenge = self._generate_pkce()
        state = secrets.token_urlsafe(16)

        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "scope": "openid profile email offline_access",
            "redirect_uri": self.redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "codex_cli_simplified_flow": "true",
            "id_token_add_organizations": "true",
            "state": state,
        }

        auth_url = f"{self.auth_url}?{urlencode(params)}"

        logger.info("Opening browser for authentication...")
        logger.info(f"If it doesn't open automatically, please visit: {auth_url}")
        webbrowser.open(auth_url)

        callback_address = (settings.OPENAI_CODEX_CALLBACK_BIND_HOST, settings.OPENAI_CODEX_CALLBACK_PORT)
        logger.info(
            f"Waiting for OAuth callback on http://{callback_address[0]}:{callback_address[1]}/auth/callback "
            f"(redirect URI: {self.redirect_uri})"
        )
        server = HTTPServer(callback_address, OAuthCallbackHandler)
        server.auth_code = None
        server.received_state = None

        # Wait for callback
        while not server.auth_code:
            server.handle_request()
            await asyncio.sleep(0.1)

        if server.received_state != state:
            raise ValueError("Invalid OAuth state: CSRF protection triggered.")

        auth_code = server.auth_code

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "grant_type": "authorization_code",
                    "code": auth_code,
                    "redirect_uri": self.redirect_uri,
                    "code_verifier": code_verifier,
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def refresh_token(self, refresh_token: str) -> Dict[str, Any]:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
            resp.raise_for_status()
            return resp.json()


class ChatGPTService:
    def __init__(self):
        self.config_dir = CONFIG_DIR
        self.creds_file = CREDS_FILE
        self.history_file = HISTORY_FILE
        self.oauth_manager = OAuthManager()
        self._ensure_config_dir()

    def _ensure_config_dir(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)

    def _load_auth(self) -> Dict[str, Any]:
        if self.creds_file.exists():
            try:
                return json.loads(self.creds_file.read_text())
            except Exception:
                pass
        return {}

    def _save_auth(self, auth: Dict[str, Any]):
        self.creds_file.write_text(json.dumps(auth, indent=2))

    async def get_authenticated_client(self, auth: Dict[str, Any]) -> str:
        if "openai-codex" not in auth:
            creds = await self.oauth_manager.login()
            auth["openai-codex"] = {"type": "oauth", **creds}
            self._save_auth(auth)

        # Check if we need to refresh
        # (For simplicity, we always refresh or handle 401, but here we'll just try to use it)
        # In a real app, we'd check expiration.

        try:
            oauth = await self.oauth_manager.refresh_token(auth["openai-codex"]["refresh_token"])
            auth["openai-codex"] = {"type": "oauth", **oauth}
            self._save_auth(auth)
            return oauth["access_token"]
        except Exception as e:
            if "openai-codex" in auth:
                # If refresh fails, try re-login
                creds = await self.oauth_manager.login()
                auth["openai-codex"] = {"type": "oauth", **creds}
                self._save_auth(auth)
                return creds["access_token"]
            raise e

    def _prepare_user_content(self, prompt: str, file_path: Optional[str] = None) -> List[ContentItem]:
        content = []
        if file_path:
            path = Path(file_path)
            if not path.exists():
                raise FileNotFoundError(f"File not found at {file_path}")

            ext = path.suffix.lower()
            image_extensions = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
                ".gif": "image/gif",
            }

            if ext in image_extensions:
                data = base64.b64encode(path.read_bytes()).decode()
                content.append(ContentItem(type="image", data=data, mimeType=image_extensions[ext]))
            else:
                text = path.read_text()
                content.append(ContentItem(type="text", text=f"File: {file_path}\n\n{text}"))

        content.append(ContentItem(type="text", text=prompt))
        return content

    def _load_history(self, continue_session: bool, disable_history: bool) -> List[ChatMessage]:
        if not disable_history and continue_session and self.history_file.exists():
            try:
                data = json.loads(self.history_file.read_text())
                return [ChatMessage(**m) for m in data]
            except Exception:
                pass
        return []

    def _save_history(self, messages: List[ChatMessage], disable_history: bool):
        if disable_history:
            return
        data = [m.model_dump() for m in messages]
        self.history_file.write_text(json.dumps(data, indent=2))

    def _extract_account_id(self, access_token: str) -> Optional[str]:
        try:
            # JWT parts: header.payload.signature
            payload_b64 = access_token.split(".")[1]
            # Add padding if needed
            padding = "=" * (4 - len(payload_b64) % 4)
            payload_json = base64.b64decode(payload_b64 + padding).decode()
            payload = json.loads(payload_json)
            return payload.get("account_id")
        except Exception:
            return None

    def _get_tools(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "function",
                "name": "add_numbers",
                "description": "Adds two numbers together and returns the sum.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "a": {"type": "number", "description": "The first number."},
                        "b": {"type": "number", "description": "The second number."},
                    },
                    "required": ["a", "b"],
                    "additionalProperties": False,
                },
                "strict": True,
            },
            {
                "type": "function",
                "name": "send_telegram_message",
                "description": "Sends a Telegram message to all configured chat IDs.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "message": {
                            "type": "string",
                            "description": "The message text to send to Telegram.",
                        }
                    },
                    "required": ["message"],
                    "additionalProperties": False,
                },
                "strict": True,
            },
        ]

    async def _call_function(self, name: str, args: Dict[str, Any]) -> Any:
        if name == "add_numbers":
            return self._add_numbers(args["a"], args["b"])
        if name == "send_telegram_message":
            return await self._send_telegram_message(args["message"])
        raise ValueError(f"Unknown tool: {name}")

    def _add_numbers(self, a: float, b: float) -> float:
        return a + b

    async def _send_telegram_message(self, message: str) -> Dict[str, Any]:
        if not settings.TELEGRAM_BOT_TOKEN:
            raise ValueError("TELEGRAM_BOT_TOKEN is not configured.")
        if not settings.TELEGRAM_CHAT_IDS:
            raise ValueError("TELEGRAM_CHAT_IDS is not configured.")

        api_url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
        sent_chat_ids: List[str] = []

        async with httpx.AsyncClient() as client:
            for chat_id in settings.TELEGRAM_CHAT_IDS:
                response = await client.post(
                    api_url,
                    json={"chat_id": chat_id, "text": message},
                    timeout=30.0,
                )
                response.raise_for_status()
                sent_chat_ids.append(chat_id)

        return {"status": "sent", "chat_ids": sent_chat_ids, "message": message}

    async def _create_response(
        self,
        client: httpx.AsyncClient,
        headers: Dict[str, str],
        input_payload: List[Dict[str, Any]] | str,
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": settings.OPENAI_CODEX_DEFAULT_MODEL,
            "input": input_payload,
            "instructions": "You are a helpful AI assistant. Use tools when needed to answer correctly.",
            "store": False,
            "stream": True,
            "text": {"verbosity": "medium"},
            "reasoning": {"effort": "medium", "summary": "concise"},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        async with client.stream(
            "POST",
            settings.OPENAI_CODEX_API_URL,
            headers=headers,
            json=payload,
            timeout=60.0,
        ) as resp:
            if resp.status_code != 200:
                error_text = await resp.aread()
                raise ValueError(f"AI Error: {error_text.decode()}")

            completed_response: Optional[Dict[str, Any]] = None
            output_text_deltas: List[str] = []

            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue

                data_str = line[6:].strip()
                if data_str == "[DONE]":
                    break

                try:
                    data = json.loads(data_str)
                except Exception:
                    continue

                msg_type = data.get("type")
                if msg_type == "response.output_text.delta":
                    output_text_deltas.append(data.get("delta", ""))
                elif msg_type == "response.completed":
                    completed_response = data.get("response", {})

            if completed_response is None:
                if output_text_deltas:
                    return {"output_text": "".join(output_text_deltas), "output": []}
                raise ValueError("AI Error: No completed response received from stream.")

            if output_text_deltas and not completed_response.get("output_text"):
                completed_response["output_text"] = "".join(output_text_deltas)

            return completed_response

    async def _extract_tool_outputs(self, response: Dict[str, Any]) -> List[Dict[str, Any]]:
        tool_outputs: List[Dict[str, Any]] = []
        for item in response.get("output", []):
            if item.get("type") != "function_call":
                continue

            args = json.loads(item.get("arguments", "{}"))
            result = await self._call_function(item["name"], args)
            tool_outputs.append(
                {
                    "type": "function_call_output",
                    "call_id": item["call_id"],
                    "output": json.dumps({"result": result}),
                }
            )
        return tool_outputs

    def _build_tool_followup_input(
        self, response: Dict[str, Any], tool_outputs: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        function_calls = [item for item in response.get("output", []) if item.get("type") == "function_call"]
        return function_calls + tool_outputs

    def _extract_text_from_response(self, response: Dict[str, Any]) -> str:
        output_text = response.get("output_text")
        if output_text:
            return output_text

        text_parts: List[str] = []
        for item in response.get("output", []):
            if item.get("type") != "message":
                continue
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    text_parts.append(part.get("text", ""))
        return "".join(text_parts).strip()

    def get_sample_tool_calling_request(self) -> Dict[str, Any]:
        """
        Sample Responses API payload for JSON-schema tool calling.

        Based on OpenAI's current function/tool calling flow for the Responses API:
        https://platform.openai.com/docs/guides/function-calling
        """
        return {
            "model": settings.OPENAI_CODEX_DEFAULT_MODEL,
            "input": "What is 12.5 plus 7.3? Use the add_numbers tool.",
            "tools": self._get_tools(),
            "tool_choice": "auto",
            "store": False,
        }

    def get_sample_tool_calling_followup(self) -> List[Dict[str, Any]]:
        """
        Sample follow-up input after your app executes the tool call.

        If the model returns an output item like:
        {
          "type": "function_call",
          "call_id": "call_123",
          "name": "add_numbers",
          "arguments": "{\"a\":12.5,\"b\":7.3}"
        }

        then your app executes the tool locally and sends the tool output back
        with a `function_call_output` item tied to the same `call_id`.
        """
        return [
            {
                "type": "function_call_output",
                "call_id": "call_123",
                "output": json.dumps({"result": 19.8}),
            }
        ]

    async def get_completion(
        self,
        prompt: str,
        file_path: Optional[str] = None,
        continue_session: bool = False,
        disable_history: bool = False,
    ) -> ChatCompletionResponse:
        auth = self._load_auth()
        access_token = await self.get_authenticated_client(auth)
        account_id = self._extract_account_id(access_token)

        user_content = self._prepare_user_content(prompt, file_path)
        messages = self._load_history(continue_session, disable_history)

        messages.append(ChatMessage(role="user", content=user_content))

        # Build the 'input' list for the Responses API
        # Each message needs role and content. Content is a list of items.
        input_messages = []
        for msg in messages:
            content_items = []
            if isinstance(msg.content, str):
                content_items.append({"type": "input_text", "text": msg.content})
            else:
                for item in msg.content:
                    if item.type == "text":
                        content_items.append({"type": "input_text", "text": item.text})
                    elif item.type == "image":
                        content_items.append({"type": "input_image", "data": item.data, "mimeType": item.mimeType})

            input_messages.append({"role": msg.role, "content": content_items})

        headers = {
            "Authorization": f"Bearer {access_token}",
            "OpenAI-Beta": "responses=experimental",
        }
        if account_id:
            headers["Chatgpt-Account-Id"] = account_id

        async with httpx.AsyncClient() as client:
            current_input: List[Dict[str, Any]] = input_messages
            tools = self._get_tools()

            for _ in range(5):
                response = await self._create_response(
                    client,
                    headers,
                    current_input,
                    tools=tools if current_input is input_messages else None,
                )
                tool_outputs = await self._extract_tool_outputs(response)

                if tool_outputs:
                    current_input = self._build_tool_followup_input(response, tool_outputs)
                    continue

                full_content = self._extract_text_from_response(response)
                if not full_content:
                    return ChatCompletionResponse(content=[], error="AI Error: No content received from response.")

                response_content = [ContentItem(type="text", text=full_content)]
                messages.append(ChatMessage(role="assistant", content=response_content))
                self._save_history(messages, disable_history)
                return ChatCompletionResponse(content=response_content)

            return ChatCompletionResponse(content=[], error="AI Error: Tool calling exceeded maximum iterations.")


chatgpt_service = ChatGPTService()


async def main():
    parser = argparse.ArgumentParser(description="ChatGPT CLI in Python")
    parser.add_argument("prompt", nargs="?", default="Hello! What is the capital of France?", help="User prompt")
    parser.add_argument("-f", "--file", help="Path to file or image")
    parser.add_argument("-c", "--continue", action="store_true", dest="continue_session", help="Continue session")
    parser.add_argument("--no-history", action="store_true", help="Disable history")
    parser.add_argument(
        "--print-tool-example",
        action="store_true",
        help="Print a sample Responses API tool-calling request and follow-up payload.",
    )

    args = parser.parse_args()

    try:
        if args.print_tool_example:
            print("# Sample tool-calling request")
            print(json.dumps(chatgpt_service.get_sample_tool_calling_request(), indent=2))
            print("\n# Sample follow-up tool output")
            print(json.dumps(chatgpt_service.get_sample_tool_calling_followup(), indent=2))
            return

        response = await chatgpt_service.get_completion(
            prompt=args.prompt,
            file_path=args.file,
            continue_session=args.continue_session,
            disable_history=args.no_history,
        )

        if response.error:
            logger.error(f"Error: {response.error}")
        else:
            for item in response.content:
                if item.type == "text":
                    print(item.text)
    except Exception as e:
        logger.exception(f"Application error: {e}")


if __name__ == "__main__":
    asyncio.run(main())
