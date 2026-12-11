"""Start the MCP server over stdio with the official client and call each tool.

  uv run python scripts/mcp_smoke.py            # search_code + get_chunk
  uv run python scripts/mcp_smoke.py --answer   # also answer_with_citations (DeepSeek)
"""

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    params = StdioServerParameters(command="uv", args=["run", "codecite", "mcp"], env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("tools:", [(t.name, t.annotations.read_only_hint) for t in tools.tools])
            res = await s.call_tool("search_code", {"query": "Where is `TransferBasketAsync` implemented?", "k": 3})
            data = json.loads(res.content[0].text)
            for h in data["hits"]:
                print(" ", h["citation"], h["symbol"], h["ranks"])
            res = await s.call_tool("get_chunk", {"chunk_id": data["hits"][0]["chunk_id"]})
            print("get_chunk:", json.loads(res.content[0].text)["citation"])
            if "--answer" in sys.argv:
                res = await s.call_tool("answer_with_citations", {"question": "How does the shop move a guest's basket to the signed-in user?"})
                txt = res.content[0].text
                print("is_error:", res.is_error if hasattr(res, "is_error") else None)
                print(txt[:1500])


asyncio.run(main())
