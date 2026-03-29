from typing import Any, Dict, List, Optional

from chatgpt_agent.types.models import ToolContext, ToolSpec


class ToolRegistry:
    def __init__(self, tools: Optional[List[ToolSpec]] = None):
        self._tools_by_name: Dict[str, ToolSpec] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: ToolSpec) -> None:
        self._tools_by_name[tool.name] = tool

    def list_schemas(self) -> List[Dict[str, Any]]:
        return [tool.as_schema() for tool in self._tools_by_name.values()]

    async def execute(self, name: str, args: Dict[str, Any], context: ToolContext) -> Any:
        tool = self._tools_by_name.get(name)
        if not tool:
            raise ValueError(f"Unknown tool: {name}")
        return await tool.handler(args, context)
