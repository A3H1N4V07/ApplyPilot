"""Read-only MCP tool for the local mock portal, exposed over stdio."""

from mcp.server import MCPServer
from playwright.async_api import async_playwright

server = MCPServer("ApplyPilot mock browser")


@server.tool()
async def inspect_mock_form() -> list[dict[str, str]]:
    """Inspect visible fields on the local ApplyPilot mock portal only."""
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.goto(
                "http://127.0.0.1:8000/mock-portal", wait_until="domcontentloaded"
            )
            if page.url != "http://127.0.0.1:8000/mock-portal":
                raise ValueError("Unexpected redirect")
            return await page.locator("input, textarea, select").evaluate_all(
                "els => els.filter(e => e.getClientRects().length).map(e => ({name:e.name, label:e.labels?.[0]?.innerText || e.name, type:e.tagName.toLowerCase()}))"
            )
        finally:
            await browser.close()


@server.tool()
async def inspect_google_form(url: str) -> list[dict[str, str]]:
    """Read visible questions from a direct Google Forms responder URL. Does not fill or submit."""
    from google_forms import inspect_form

    return await inspect_form(url)


if __name__ == "__main__":
    server.run(transport="stdio")
