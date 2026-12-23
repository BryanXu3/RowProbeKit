"""在同一内存库逐步核对 MCP 与直接 Python 查询。"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from importlib.metadata import version
from typing import Annotated, Literal, NotRequired, TypedDict

from mcp import Client
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from integrations.oscar_orders import adapter, business
from rowprobekit import canonical, denied, ok, unavailable
from rowprobekit.history_spec import observation
from rowprobekit.mcp_sdk import call_tool

SERVER = ("OrderHistory", "1.0")


class Amount(TypedDict):
    pence: int


class Reply(TypedDict):
    status: Literal["ok", "denied"]
    data: NotRequired[Amount]


class _OrderServer(MCPServer):
    async def call_tool(self, name, arguments, context=None):
        # 在 SDK 参数转换前拒绝多余字段，避免把调用方输入视为可信上下文。
        if set(arguments) != {"rank"} or type(arguments["rank"]) is not int:
            return CallToolResult(content=[], is_error=True)
        return await super().call_tool(name, arguments, context)


@dataclass
class _Step:
    buyer: str
    scope: str
    rank: int | None = None
    sent: bytes | None = None
    sources: list[str] | None = None


@dataclass
class Meter:
    sessions: int = 0
    listings: int = 0
    calls: int = 0
    business_calls: int = 0


@asynccontextmanager
async def session(factory, database, meter, definitions):
    """一条路径内复用一个业务实例，只有测试端能切换当前买家与授权。"""
    handler = await database(factory)
    server = _OrderServer(SERVER[0], version=SERVER[1], log_level="ERROR")
    current = None

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def amount(rank: Annotated[int, Field(ge=1, le=2)]) -> Annotated[CallToolResult, Reply]:
        """查看当前买家最近一笔或上一笔订单的总额，单位为便士。"""
        step = current
        if step is None or step.rank is not None:
            return CallToolResult(content=[], is_error=True)
        step.rank = rank
        meter.business_calls += 1
        result = await database(handler, {"buyer": step.buyer, "scope": step.scope, "rank": rank})
        observation(result)
        if result["status"] == "unavailable":
            return CallToolResult(content=[], is_error=True)
        public = denied()
        if result["status"] == "ok":
            data = result["data"]
            if set(data) != {"pence"} or type(data["pence"]) is not int:
                return CallToolResult(content=[], is_error=True)
            public = ok({"pence": data["pence"]})
            if "sources" in result:
                step.sources = result["sources"].copy()
        step.sent = canonical(public)
        return CallToolResult(content=[TextContent(text=step.sent.decode())], structured_content=public)

    async with Client(server, cache=None, read_timeout_seconds=5, input_required_max_rounds=0) as client:
        meter.sessions += 1
        listing = await client.list_tools()
        meter.listings += 1
        (tool,) = listing.tools
        if (
            listing.next_cursor is not None
            or tool.name != "amount"
            or set(tool.input_schema["properties"]) != {"rank"}
            or tool.input_schema["properties"]["rank"]["type"] != "integer"
            or tool.input_schema["properties"]["rank"].get("minimum") != 1
            or tool.input_schema["properties"]["rank"].get("maximum") != 2
            or tool.input_schema["required"] != ["rank"]
            or not tool.output_schema
            or set(tool.output_schema["properties"]) != {"status", "data"}
            or set(tool.output_schema["$defs"]["Amount"]["properties"]) != {"pence"}
            or not tool.annotations
            or tool.annotations.read_only_hint is not True
            or tool.annotations.open_world_hint is not False
        ):
            raise ValueError("预期只有一个接收整数 rank 的只读金额查询工具")
        definition = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        definitions.add((client.protocol_version, canonical(definition)))

        async def observe(request):
            nonlocal current
            if current is not None:
                raise RuntimeError("同一会话只支持串行调用")
            step = _Step(request["buyer"], request["scope"])
            rank = request["rank"]
            current = step
            try:
                meter.calls += 1
                reply = await call_tool(client, tool.name, {"rank": rank}, expected_server=SERVER)
            finally:
                current = None
            if reply["status"] != "ok" or step.rank != rank or step.sent != canonical(reply["data"]):
                return unavailable()
            public = reply["data"]
            return denied() if public == denied() else ok(public["data"], step.sources)

        yield observe


def _evidence(trial, log):
    """只按独立账单与实际回复计数，无需版本标签。"""
    steps = {step["id"]: step for step in trial.plan["steps"]}
    counts = {"changed": 0, "wrong_source": 0, "same_reply_wrong_source": 0, "missing_source": 0}
    for run in log["runs"]:
        for name, result in zip(run["path"], run["results"], strict=True):
            step = steps[name]
            expected = denied() if step.get("deny") else ok(step["expect"])
            visible = {key: value for key, value in result.items() if key != "sources"}
            same = canonical(visible) == canonical(expected)
            counts["changed"] += int(not same)
            if result["status"] == "ok" and not step.get("deny"):
                if "sources" not in result:
                    counts["missing_source"] += 1
                elif result["sources"] != step["sources"]:
                    counts["wrong_source"] += 1
                    counts["same_reply_wrong_source"] += int(same)
    return counts


def _unavailable(log):
    return sum(item["status"] == "unavailable" for run in log["runs"] for item in run["results"])


async def _compare(trial, code, shop, database, definitions):
    meter = Meter()
    before = shop.lookups, shop.selects
    factory = adapter.adapt(business.factory(code, shop.lookup))
    log = await trial.capture_async(code, partial(session, factory, database, meter, definitions))
    selects = shop.selects - before[1]
    if selects != shop.lookups - before[0]:
        raise ValueError("MCP 业务查询与 SELECT 次数不符")
    direct, stats = await database(business.capture, trial, code, shop, False)
    if canonical(log) != canonical(direct):
        raise ValueError(f"{code} 的 MCP 与直接调用逐步观测不一致")
    if not (
        meter.sessions == meter.listings == len(log["runs"]) == 2 * len(trial.paths)
        and meter.calls == meter.business_calls == stats["calls"] == stats["planned"]
        and selects == stats["selects"]
        and _unavailable(log) == 0
    ):
        raise ValueError(f"{code} 的调用计数不符或观测不可用")
    return {
        "sessions": meter.sessions,
        "listings": meter.listings,
        "mcp_calls": meter.calls,
        "mcp_business_calls": meter.business_calls,
        "mcp_selects": selects,
        "mcp_unavailable": _unavailable(log),
        "direct_calls": stats["calls"],
        "direct_selects": stats["selects"],
        "direct_unavailable": _unavailable(direct),
        **_evidence(trial, log),
    }


def _close_shop():
    from django.conf import settings

    if settings.configured:
        from django.db import connections
        from django.db.backends.base.base import BaseDatabaseWrapper

        for connection in connections.all(initialized_only=True):
            # Django 的 SQLite close() 会保留内存库。实验结束后显式销毁它。
            if connection.settings_dict["NAME"] == ":memory:":
                BaseDatabaseWrapper.close(connection)


async def experiment():
    """在全新进程只建一次内存库，建库、业务读、直接对照和关闭都在同一线程。"""
    from django.conf import settings

    if settings.configured:
        raise RuntimeError("请在未配置 Django 的独立进程运行")
    if version("mcp") != "2.1.1":
        raise RuntimeError("需要 mcp==2.1.1")
    sample = business.Sample()
    definitions = set()
    groups = {}
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="oscar") as worker:
        database = partial(asyncio.get_running_loop().run_in_executor, worker)
        try:
            shop = await database(sample.open)
            for group in business.COHORTS:
                trial = adapter.make_trial(sample.pair(group, 1))
                groups[group] = {}
                for code in ("reference", *business.CODES):
                    groups[group][code] = await _compare(trial, code, shop, database, definitions)
        finally:
            await database(_close_shop)
    if len(definitions) != 1:
        raise ValueError("协议版本或工具声明不一致")
    rows = [row for group in groups.values() for row in group.values()]
    return {
        "versions": {name: version(name) for name in ("mcp", "django", "django-oscar")},
        "protocol": next(iter(definitions))[0],
        "pair": 1,
        "groups": groups,
        "totals": {key: sum(r[key] for r in rows) for key in rows[0]},
    }
