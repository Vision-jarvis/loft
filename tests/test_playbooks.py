"""Every playbook step must name a tool, operation, job and setting that really exists, with arguments the tool really takes.
A playbook that drifts out of date fails here instead of misleading Claude."""
import asyncio
import json

import httpx
import pytest

from pigeon import mcp_server
from pigeon.agent.ops import BROWSER_OPS, STATE_OPS
from pigeon.agent.state import DEFAULT_SETTINGS
from pigeon.mcp import Backend, build_server
from pigeon.playbooks import PLAYBOOKS, RULES, catalog, get, render_markdown


@pytest.fixture(scope="module")
def tools():
    b = Backend(base="http://x/v1", key="k", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[])))
    mine = asyncio.run(build_server(b).list_tools())
    direct = asyncio.run(mcp_server.server.list_tools())  # browse_reddit_feed, read_reddit_thread, ...
    return {t.name: t.input_schema for t in [*mine, *direct]}


def steps():  # a list, so pytest can parametrize it
    return list(_steps())


def _steps():
    for name, pb in PLAYBOOKS.items():
        for i, st in enumerate(pb["steps"], 1):
            yield pytest.param(name, i, st, id=f"{name}#{i}")


@pytest.mark.parametrize("name,i,st", steps())
def test_each_step_is_a_real_call(tools, name, i, st):
    assert st["why"].strip()
    if st.get("human"):
        assert st["tool"] is None, "a human step is not a tool call"
        return
    assert st["tool"] in tools, f"{name} step {i}: no such tool {st['tool']!r}"
    schema, args = tools[st["tool"]], st["args"]
    props, required = schema.get("properties", {}), schema.get("required", [])
    assert set(args) <= set(props), f"{name} step {i}: {st['tool']} has no argument(s) {sorted(set(args) - set(props))}"
    assert set(required) <= set(args), f"{name} step {i}: {st['tool']} needs {sorted(set(required) - set(args))}"
    if st["tool"] == "agent_op":
        assert args["op"] in STATE_OPS, f"{name} step {i}: no operation {args['op']!r}"
        for k in (args.get("args", {}).get("pairs") or {}):
            assert k in DEFAULT_SETTINGS, f"{name} step {i}: no setting {k!r}"
    if st["tool"] == "agent_job":
        assert args["kind"] in BROWSER_OPS, f"{name} step {i}: no job {args['kind']!r}"


def test_every_playbook_says_when_to_stop_and_when_it_is_done():
    for name, pb in PLAYBOOKS.items():
        assert pb["title"] and pb["when"] and pb["steps"] and pb["stop_if"] and pb["done_when"], name


def test_claude_is_the_writer_everywhere_it_matters():
    uses = lambda tool: {n for n, pb in PLAYBOOKS.items() for s in pb["steps"] if s["tool"] == tool}
    assert "write_dms" in PLAYBOOKS and "write_dms" in uses("lead_edit")
    assert "handle_replies" in uses("reply_dm") and "comment_campaign" in uses("opportunity_edit") and "publish_a_post" in uses("idea_add")
    # nothing tells Claude to have the agent write for it
    banned = [(n, s["args"].get("op")) for n, pb in PLAYBOOKS.items() for s in pb["steps"] if s["tool"] == "agent_op" and s["args"].get("op") in ("lead_write", "ideas_generate")]
    assert not banned, banned


def test_reading_replies_and_sending_are_covered(tools):
    covered = {s["tool"] for pb in PLAYBOOKS.values() for s in pb["steps"]}
    for must in ("send_lead", "post_comment", "reply_dm", "submit_post", "agent_run", "fleet_run", "review_queue", "profile_create",
                 "extension_install", "agent_stop", "profile_stop", "read_reddit_thread", "browse_reddit_feed", "opportunity_add",
                 "reply_engagement", "engagements", "read_conversation"):
        assert must in covered, f"no playbook uses {must}"


def test_catalog_get_and_markdown():
    assert [c["name"] for c in catalog()] == list(PLAYBOOKS)
    assert get("write_dms")["rules"] == RULES and "YOU write every DM, comment, post and reply" in RULES[0]
    with pytest.raises(KeyError, match="choices"):
        get("nope")
    md = render_markdown()
    assert all(f"`{n}`" in md for n in PLAYBOOKS)


def test_playbook_tools_work_through_the_server():
    b = Backend(base="http://x/v1", key="k", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[])))
    srv = build_server(b)
    res = asyncio.run(srv.call_tool("playbook", {"name": "handle_replies"}))
    pb = json.loads(res.content[0].text)
    assert pb["name"] == "handle_replies" and "reply_dm" in [x["tool"] for x in pb["steps"]] and pb["rules"] and pb["guide"]
    with pytest.raises(Exception, match="no playbook 'nope'; choices:"):  # the reason must reach Claude, not "Error executing tool"
        asyncio.run(srv.call_tool("playbook", {"name": "nope"}))
