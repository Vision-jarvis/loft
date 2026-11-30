"""Test suite for Pigeon MCP server."""
import asyncio
import json
from pathlib import Path

from pigeon.mcp_server import server


def _extract_result(res) -> dict:
    assert not res.is_error
    assert len(res.content) > 0
    return json.loads(res.content[0].text)


def test_mcp_tool_listing():
    """Verify that all required Pigeon automation tools are registered with schemas."""
    async def _run():
        tools = await server.list_tools()
        tool_names = [t.name for t in tools]
        print(f"Registered MCP Tools: {tool_names}")

        required_tools = [
            "get_profile_status",
            "browse_reddit_feed",
            "read_reddit_thread",
            "post_reddit_comment",
            "send_reddit_dm",
            "configure_logging_sop",
            "get_proof_screenshot"
        ]
        for req in required_tools:
            assert req in tool_names, f"Missing required MCP tool: {req}"
    asyncio.run(_run())


def test_mcp_profile_status():
    """Verify get_profile_status tool invocation."""
    async def _run():
        res = await server.call_tool("get_profile_status", {})
        result = _extract_result(res)
        assert result.get("ok") is True
        assert "proxy" in result
        assert "fingerprint" in result
        assert "logging_sop" in result
    asyncio.run(_run())


def test_mcp_comment_dry_run():
    """Verify post_reddit_comment in safe dry-run mode."""
    async def _run():
        res = await server.call_tool("post_reddit_comment", {
            "thread_url": "https://www.reddit.com/r/webdev/comments/1y7o1c9/",
            "comment_text": "Sample test comment preview",
            "dry_run": True
        })
        result = _extract_result(res)
        assert result.get("ok") is True
        assert result.get("mode") == "dry_run"
        assert result["preview"]["comment_text"] == "Sample test comment preview"
    asyncio.run(_run())


def test_mcp_dm_dry_run():
    """Verify send_reddit_dm in safe dry-run mode."""
    async def _run():
        res = await server.call_tool("send_reddit_dm", {
            "recipient": "Curious-Mind9401",
            "message": "Hi - test message",
            "dry_run": True
        })
        result = _extract_result(res)
        assert result.get("ok") is True
        assert result.get("mode") == "dry_run"
        assert result["preview"]["recipient"] == "Curious-Mind9401"
    asyncio.run(_run())


def test_mcp_logging_sop_configure():
    """Verify configure_logging_sop switches presets properly."""
    async def _run():
        res = await server.call_tool("configure_logging_sop", {"preset": "stealth"})
        result = _extract_result(res)
        assert result.get("ok") is True
        assert result.get("active_preset") == "stealth"

        # Reset back to standard
        res2 = await server.call_tool("configure_logging_sop", {"preset": "standard"})
        result2 = _extract_result(res2)
        assert result2.get("active_preset") == "standard"
    asyncio.run(_run())


def test_mcp_get_proof_screenshot():
    """Verify get_proof_screenshot returns valid base64 image data."""
    async def _run():
        test_img = "comment_posted_webdev.png"
        if Path(test_img).exists():
            res = await server.call_tool("get_proof_screenshot", {"image_path": test_img})
            result = _extract_result(res)
            assert result.get("ok") is True
            assert len(result.get("base64", "")) > 100
            assert result.get("format") == "png"
    asyncio.run(_run())
