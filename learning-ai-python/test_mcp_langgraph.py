import asyncio
from fastmcp import Client
from langchain_core.tools import tool

MCP_URL = "http://127.0.0.1:8765/mcp"


@tool
async def get_merchant_transactions(merchant_id: str) -> str:
    """Fetch transactions for a given merchant from the finops-copilot MCP server."""
    async with Client(MCP_URL) as client:
        result = await client.call_tool(
            "get_merchant_transactions",
            {"merchant_id": merchant_id},
        )
        return str(result)


async def main():
    # 1. Discover tools directly from the running MCP server
    async with Client(MCP_URL) as client:
        mcp_tools = await client.list_tools()
        print("Loaded MCP tools:", [t.name for t in mcp_tools])

    # 2. Invoke the LangChain-wrapped MCP tool (ready for LangGraph)
    result = await get_merchant_transactions.ainvoke({"merchant_id": "M-101"})
    print("M-101 transactions:", result)


if __name__ == "__main__":
    asyncio.run(main())