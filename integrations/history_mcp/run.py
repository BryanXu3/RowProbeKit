"""在同一条进程内 MCP 连接上依次重放一段合成报销查询。"""

from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from importlib.metadata import version
from typing import Annotated

from mcp import Client
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from rowprobekit import HistoryTrial, canonical, denied, ok, unavailable, validate_history
from rowprobekit.history_demo import METHODS, expense_factory, expense_plan
from rowprobekit.mcp_sdk import call_tool
from rowprobekit.spec import validate_observation

SERVER = ("Expenses", "1.0")


@dataclass
class _Step:
    """仅在本次调用期间有效。来源和业务回复的比对依据都留在测试进程中。"""

    context: dict
    ref: str | None = None
    sent: bytes | None = None
    sources: list[str] | None = None


@asynccontextmanager
async def session(factory, *, definitions=None):
    """每条路径新建业务实例、服务端和客户端，路径内串行复用。"""
    handler = factory()
    server = MCPServer(SERVER[0], version=SERVER[1], log_level="ERROR")
    current = None

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def lookup(ref: str) -> Annotated[CallToolResult, dict[str, str | dict]]:
        """查询当前授权视图下的报销单。"""
        step = current
        if step is None or step.ref is not None:
            return CallToolResult(content=[], is_error=True)
        step.ref = ref
        result = handler({**step.context, "ref": ref})
        validate_observation(result)
        if result["status"] == "unavailable" or "fetch" in result:
            return CallToolResult(content=[], is_error=True)
        public = denied() if result["status"] == "denied" else ok(result["data"])
        step.sent = canonical(public)
        if "sources" in result:
            step.sources = result["sources"].copy()
        return CallToolResult(content=[TextContent(text=step.sent.decode())], structured_content=public)

    async with Client(server, cache=None, read_timeout_seconds=5, input_required_max_rounds=0) as client:
        listing = await client.list_tools()
        (tool,) = listing.tools
        if (
            listing.next_cursor is not None
            or tool.name != "lookup"
            or set(tool.input_schema["properties"]) != {"ref"}
            or tool.input_schema["properties"]["ref"]["type"] != "string"
            or tool.input_schema["required"] != ["ref"]
            or not tool.output_schema
        ):
            raise ValueError("预期只声明一个接收 ref 字符串的查询工具")
        if definitions is not None:
            definition = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
            definitions.add((client.protocol_version, canonical(definition)))

        async def observe(request):
            nonlocal current
            if current is not None:
                raise RuntimeError("同一会话内的查询必须依次执行")
            # 只有测试端可以在相邻步骤间更换服务端上下文。单号由 MCP 调用提供。
            step = _Step({key: request[key] for key in ("tenant", "view", "active")})
            ref = request["ref"]
            current = step
            try:
                reply = await call_tool(client, tool.name, {"ref": ref}, expected_server=SERVER)
            finally:
                current = None
            if reply["status"] != "ok" or step.ref != ref or step.sent != canonical(reply["data"]):
                return unavailable()
            business = reply["data"]
            if business == denied():
                return denied(step.sources)
            return ok(business["data"], step.sources)

        yield observe


def mcp_factory(method, *, definitions=None):
    """返回零参数工厂。每次 async with factory() 都从空缓存开始。"""
    return partial(session, expense_factory(method), definitions=definitions)


def _trial():
    if version("mcp") != "2.1.1":
        raise RuntimeError("本示例需要 mcp==2.1.1")
    return HistoryTrial(expense_plan())


async def compare_method(method):
    """以无缓存版本为对照。仅在完整的 MCP 报告与同步报告相同时返回。"""
    trial = _trial()
    definitions = set()
    report = await trial.compare_async(
        mcp_factory("control", definitions=definitions),
        mcp_factory(method, definitions=definitions),
        before="control",
        after=method,
    )
    reference = trial.compare(
        expense_factory("control"), expense_factory(method), before="control", after=method
    )
    if len(definitions) != 1 or canonical(report) != canonical(reference):
        raise ValueError("MCP 协议、工具声明或完整对比报告未复现")
    validate_history(report)
    return report


def _count(counts, step, result):
    """独立按计划中的业务预期计数。撤权后仍成功单列为回复错误。"""
    counts["calls"] += 1
    expected = denied() if step.get("deny") else ok(step["expect"])
    visible = {key: value for key, value in result.items() if key != "sources"}
    if canonical(visible) != canonical(expected):
        counts["changed"] += 1
    if step.get("deny") or result["status"] != "ok":
        return
    if "sources" not in result:
        counts["missing_source"] += 1
    elif result["sources"] != step["sources"]:
        counts["wrong_source"] += 1


async def experiment():
    """逐次核对独立同步重放，再按合成计划汇总各版本偏差。"""
    trial = _trial()
    steps = {step["id"]: step for step in trial.plan["steps"]}
    definitions = set()
    summary = {}
    for method in ("control", *METHODS):
        log = await trial.capture_async(method, mcp_factory(method, definitions=definitions))
        reference = trial.capture(method, expense_factory(method))
        if canonical(log) != canonical(reference):
            raise ValueError(f"{method} 的逐步采集和同步重放不一致")
        counts = {"sessions": 0, "calls": 0, "changed": 0, "wrong_source": 0, "missing_source": 0}
        for run in log["runs"]:
            counts["sessions"] += 1
            for name, result in zip(run["path"], run["results"], strict=True):
                if result["status"] == "unavailable":
                    raise ValueError(f"{method} 的调用缺少可用证据")
                _count(counts, steps[name], result)
        summary[method] = counts
    if len(definitions) != 1:
        raise ValueError("重放期间协议版本或工具声明发生变化")
    return summary
