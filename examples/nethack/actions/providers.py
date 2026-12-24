# Copyright 2026 Katteli Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""One conversation per play invocation. Only adapters know the model protocol."""

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Protocol


@dataclass
class Reply:
    session: str
    message: str
    plan: str
    cost: float = 0.0
    usage: dict | None = None


def claude_usage(data):
    """Claude reports cache reads and writes separately from new input."""
    if not data or "input_tokens" not in data or "output_tokens" not in data:
        return None
    cached = data.get("cache_read_input_tokens", 0) or 0
    written = data.get("cache_creation_input_tokens", 0) or 0
    return dict(
        input=data["input_tokens"] + cached + written,
        cached=cached,
        cache_write=written,
        output=data["output_tokens"],
    )


def codex_usage(total, previous):
    """Difference of the latest cumulative thread counters, including cached input."""
    if not total or not {"inputTokens", "outputTokens"} <= total.keys():
        return None
    fields = {
        "input": "inputTokens",
        "output": "outputTokens",
        "cached": "cachedInputTokens",
        "reasoning": "reasoningOutputTokens",
    }
    delta = {
        name: total[key] - previous.get(key, 0)
        for name, key in fields.items()
        if key in total
    }
    return delta if min(delta.values()) >= 0 else None


class Conversation(Protocol):
    async def turn(self, prompt: str) -> Reply: ...


@asynccontextmanager
async def claude(system, tools, call, model, effort):
    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeAgentOptions,
        ClaudeSDKClient,
        ResultMessage,
        create_sdk_mcp_server,
        tool,
    )

    def register(spec):
        async def handle(args):
            return await call(spec["name"], args)

        return tool(spec["name"], spec["description"], spec["inputSchema"])(handle)

    server = create_sdk_mcp_server(name="nethack", tools=[register(t) for t in tools])
    options = ClaudeAgentOptions(
        model=model or "claude-opus-5-5",
        effort=effort,
        system_prompt=system,
        mcp_servers={"nethack": server},
        tools=[],
        allowed_tools=["mcp__nethack__" + t["name"] for t in tools],
        permission_mode="dontAsk",
    )

    class Claude:
        total = 0.0

        async def turn(self, prompt):
            await client.query(prompt)
            plan = message = ""
            async for event in client.receive_response():
                if isinstance(event, AssistantMessage):
                    message = event.uuid or message
                    plan = (
                        "".join(getattr(b, "text", "") for b in event.content) or plan
                    )
                elif isinstance(event, ResultMessage):
                    if event.is_error:
                        raise RuntimeError(event.result or event.subtype)
                    total = event.total_cost_usd or self.total
                    cost = max(0.0, total - self.total)
                    self.total = total
                    return Reply(
                        event.session_id,
                        message,
                        plan,
                        cost,
                        claude_usage(getattr(event, "usage", None)),
                    )
            raise RuntimeError("Claude ended without a result")

    async with ClaudeSDKClient(options=options) as client:
        yield Claude()


class CodexStalled(RuntimeError):
    """The controller stopped responding between tools. Preserve completed orders."""

    def __init__(self, reply):
        super().__init__("Codex stopped responding between NetHack orders")
        self.reply = reply


class Codex:
    """Serial JSON-RPC over the Codex app-server's standard streams."""

    idle_seconds = 90

    def __init__(self, process, call, effort):
        self.process = process
        self.call = call
        self.effort = effort
        self.serial = 0
        self.usage = {}

    async def send(self, **message):
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        await self.process.stdin.drain()

    async def receive(self):
        line = await self.process.stdout.readline()
        if not line:
            raise RuntimeError("Codex app-server closed its output")
        return json.loads(line)

    async def request(self, method, **params):
        self.serial += 1
        await self.send(id=self.serial, method=method, params=params)
        while True:
            event = await self.receive()
            if "method" in event:
                if "id" in event:
                    await self.reject(event)
                continue
            if event.get("id") == self.serial:
                if "error" in event:
                    raise RuntimeError(event["error"]["message"])
                return event["result"]

    async def reject(self, event):
        await self.send(
            id=event["id"], error={"code": -32601, "message": "Unsupported request"}
        )

    async def start(self, system, tools, model):
        await self.request(
            "initialize",
            clientInfo={"name": "nethack", "version": "1.0"},
            capabilities={"experimentalApi": True},
        )
        await self.send(method="initialized")
        response = await self.request(
            "thread/start",
            baseInstructions=system + "\nUse only the supplied NetHack tools.",
            dynamicTools=tools,
            sandbox="read-only",
            approvalPolicy="never",
            ephemeral=True,
            model=model,
            config={
                "features.shell_tool": False,
                "features.multi_agent": False,
                "web_search": "disabled",
                "mcp_servers": {},
            },
        )
        self.thread = response["thread"]["id"]

    async def turn(self, prompt):
        turn = ""
        total = None
        plan = ""
        timer = asyncio.timeout(self.idle_seconds)
        try:
            async with timer:
                response = await self.request(
                    "turn/start",
                    threadId=self.thread,
                    effort=self.effort,
                    input=[{"type": "text", "text": prompt}],
                )
                turn = response["turn"]["id"]
                while True:
                    event = await self.receive()
                    method = event.get("method")
                    data = event.get("params", {})
                    if "id" in event:
                        if (
                            method != "item/tool/call"
                            or data.get("threadId") != self.thread
                            or data.get("turnId") != turn
                        ):
                            await self.reject(event)
                            continue
                        # Machine operations own their deadlines. Never cancel a move
                        # or rewind merely because the controller has been waiting.
                        timer.reschedule(None)
                        result = await self.call(data["tool"], data["arguments"])
                        timer.reschedule(
                            asyncio.get_running_loop().time() + self.idle_seconds
                        )
                        await self.send(
                            id=event["id"],
                            result={
                                "success": not result.get("is_error", False),
                                "contentItems": [
                                    {"type": "inputText", "text": b["text"]}
                                    for b in result["content"]
                                ],
                            },
                        )
                    elif data.get("threadId") == self.thread:
                        if (
                            method == "thread/tokenUsage/updated"
                            and data.get("turnId") == turn
                        ):
                            total = data["tokenUsage"]["total"]
                        elif (
                            method == "item/completed"
                            and data["item"]["type"] == "agentMessage"
                        ):
                            plan = data["item"]["text"]
                        elif method == "turn/completed" and data["turn"]["id"] == turn:
                            if data["turn"]["status"] != "completed":
                                raise RuntimeError(
                                    data["turn"].get("error") or data["turn"]["status"]
                                )
                            usage = codex_usage(total, self.usage)
                            if total:
                                self.usage = total
                            return Reply(self.thread, turn, plan, usage=usage)
        except TimeoutError as error:
            if not timer.expired():
                raise
            partial = Reply(self.thread, turn, "", usage=codex_usage(total, self.usage))
            raise CodexStalled(partial) from error


@asynccontextmanager
async def app_server(call, effort):
    process = await asyncio.create_subprocess_exec(
        "codex",
        "app-server",
        "--listen",
        "stdio://",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=16 * 1024 * 1024,
    )
    try:
        yield Codex(process, call, effort)
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()


@asynccontextmanager
async def codex(system, tools, call, model, effort):
    """Retry a stalled startup once, before the client can issue game orders."""
    for attempt in range(2):
        async with app_server(call, effort) as client:
            try:
                async with asyncio.timeout(client.idle_seconds):
                    await client.start(system, tools, model)
            except TimeoutError:
                if attempt:
                    raise
                continue
            yield client
            return


PROVIDERS = {"claude": claude, "codex": codex}
