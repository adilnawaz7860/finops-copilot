from fastmcp import FastMCP
from tools import list_merchant_transactions, flag_entry  # import your actual functions

mcp = FastMCP("Financial Operations Copilot")


@mcp.tool()
def get_merchant_transactions(merchant_id: str) -> dict:
    """List transactions for a given merchant."""
    return list_merchant_transactions(merchant_id=merchant_id)


@mcp.tool()
def flag_merchant_entry(transaction_id: str, reason: str) -> dict:
    """Flag a suspicious transaction entry for manual compliance review."""
    return flag_entry(transaction_id=transaction_id, reason=reason)


@mcp.resource("copilot://info")
def copilot_info() -> str:
    """Basic metadata about this MCP server."""
    return "Financial Operations Copilot MCP server (tools: get_merchant_transactions, flag_merchant_entry)"


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False, log_level="ERROR")