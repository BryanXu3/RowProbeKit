"""只供本机采集进程按预定顺序调用的 Oscar stdio 工具。"""

import asyncio
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal, NotRequired, TypedDict

from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "src"), str(root)]

from rowprobekit import canonical

SERVER = ("OrderReadAudit", "1.0")
REF_PATTERN = "^[0-9a-f]{32}$"


class Amount(TypedDict):
    pence: int


class Reply(TypedDict):
    status: Literal["ok", "denied"]
    data: NotRequired[Amount]


def _reply(public):
    if type(public) is not dict or not (
        public == {"status": "denied"}
        or (
            set(public) == {"status", "data"}
            and public["status"] == "ok"
            and type(public["data"]) is dict
            and set(public["data"]) == {"pence"}
            and type(public["data"]["pence"]) is int
        )
    ):
        raise ValueError("意外的业务回复")
    return CallToolResult(content=[TextContent(text=canonical(public).decode())], structured_content=public)


class _OrderServer(MCPServer):
    def __init__(self, replay, executor, evidence):
        super().__init__(SERVER[0], version=SERVER[1], log_level="ERROR")
        self._replay = replay
        self._executor = executor
        self._evidence = evidence
        self._seen: set[str] = set()
        self.ready = True
        self.add_tool(self.latest, annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))

    async def call_tool(self, name, arguments, context=None):
        # 在 SDK 转换参数前拒绝多余字段，同时占用本轮。未成功落盘时不得再前进。
        if (
            not self.ready
            or name != "latest"
            or type(arguments) is not dict
            or set(arguments) != {"ref"}
            or type(arguments["ref"]) is not str
            or not re.fullmatch(REF_PATTERN, arguments["ref"])
            or arguments["ref"] in self._seen
        ):
            return CallToolResult(content=[], is_error=True)
        self.ready = False
        self._seen.add(arguments["ref"])
        try:
            reply = await super().call_tool(name, arguments, context)
        except Exception:  # noqa: BLE001 - 业务、SDK 和写入异常均不可回传原文。
            return CallToolResult(content=[], is_error=True)
        self.ready = not reply.is_error
        return reply

    async def latest(
        self, ref: Annotated[str, Field(pattern=REF_PATTERN)]
    ) -> Annotated[CallToolResult, Reply]:
        """查询当前顾客最近一笔订单的总额，单位为便士。"""
        public, detail = await asyncio.get_running_loop().run_in_executor(
            self._executor, self._replay.next, ref
        )
        if (
            type(detail) is not dict
            or detail.get("ref") != ref
            or type(detail.get("seq")) is not int
            or detail["seq"] != len(self._seen)
        ):
            raise ValueError("关联号或序号不符")
        result = _reply(public)
        self._evidence.write(canonical(detail) + b"\n")
        self._evidence.flush()
        return result


def _private_file(name):
    return open(name, "xb", opener=lambda path, flags: os.open(path, flags, 0o600))


@contextmanager
def session(scope, factory):
    directory = Path.cwd().stat()
    if directory.st_uid != os.geteuid() or directory.st_mode & 0o077:
        raise ValueError("需要私有临时目录")
    with _private_file("evidence.ndjson") as evidence, ThreadPoolExecutor(max_workers=1) as executor:
        with redirect_stdout(sys.stderr):
            replay = executor.submit(factory, scope).result()
        try:
            yield _OrderServer(replay, executor, evidence)
        finally:
            with redirect_stdout(sys.stderr):
                executor.submit(replay.close).result()


def main(argv):
    if len(argv) != 1 or argv[0] not in ("demo", "matched", "full") or version("mcp") != "2.1.1":
        return 2
    try:
        with redirect_stdout(sys.stderr):
            from integrations.oscar_stdio.playback import Replay

        with session(argv[0], Replay) as server:
            server.run(transport="stdio")
            if not server.ready:
                return 1
        marker = _private_file("closed.json")
        try:
            with marker:
                marker.write(b'{"closed":true}\n')
        except OSError:
            # 只清理由当前进程独占创建、但未写完或无法关闭的标记。
            Path("closed.json").unlink(missing_ok=True)
            raise
    except Exception:  # noqa: BLE001 - 启动、传输或关闭失败均不输出业务细节。
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
