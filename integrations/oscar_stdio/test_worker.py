"""用本地 SDK 和替身验证接收参数、证据及进程收尾。"""

import asyncio
import sys
import threading
import unittest
from contextlib import chdir
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from mcp import Client

from integrations.oscar_stdio import worker
from rowprobekit import canonical, denied, ok, unavailable
from rowprobekit.mcp_sdk import adapt_result

FIRST = "0123456789abcdef" * 2
SECOND = "1" * 32
LOG = Path("evidence.ndjson")
CLOSED = Path("closed.json")


class FakeReplay:
    def __init__(self, scope):
        self.scope = scope
        self.threads = [threading.current_thread()]
        self.refs = []
        self.closed = False

    def next(self, ref):
        self.threads.append(threading.current_thread())
        self.refs.append(ref)
        public = ok({"pence": 137}) if ref == FIRST else denied()
        return public, {"seq": len(self.refs), "ref": ref, "hits": int(ref == FIRST)}

    def close(self):
        self.threads.append(threading.current_thread())
        self.closed = True


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))

    def assert_error(self, result):
        self.assertTrue(result.is_error)
        self.assertEqual(result.content, [])
        self.assertIsNone(result.structured_content)
        self.assertEqual(adapt_result(result, expected_server=worker.SERVER), unavailable())

    async def test_contract_arguments_thread_and_immediate_private_evidence(self):
        created = []

        def factory(scope):
            created.append(FakeReplay(scope))
            return created[-1]

        with worker.session("matched", factory) as server:
            (replay,) = created
            self.assertEqual(replay.scope, "matched")
            self.assertIsNot(replay.threads[0], threading.current_thread())
            self.assertEqual(S_IMODE(LOG.stat().st_mode), 0o600)
            async with Client(
                server, cache=None, read_timeout_seconds=5, input_required_max_rounds=0
            ) as client:
                listing = await client.list_tools()
                (tool,) = listing.tools
                self.assertIsNone(listing.next_cursor)
                self.assertEqual(tool.name, "latest")
                self.assertIs(tool.annotations.read_only_hint, True)
                self.assertIs(tool.annotations.open_world_hint, False)
                self.assertEqual(tool.input_schema["required"], ["ref"])
                self.assertEqual(set(tool.input_schema["properties"]), {"ref"})
                field = tool.input_schema["properties"]["ref"]
                self.assertEqual((field["type"], field["pattern"]), ("string", "^[0-9a-f]{32}$"))
                self.assertEqual(set(tool.output_schema["properties"]), {"status", "data"})
                self.assertEqual(set(tool.output_schema["$defs"]["Amount"]["properties"]), {"pence"})

                bad = [
                    None,
                    7,
                    False,
                    {},
                    [],
                    FIRST.upper(),
                    FIRST[:-1],
                    FIRST + "0",
                    FIRST + "\n",
                    "g" * 32,
                ]
                for args in [{}, {"ref": FIRST, "buyer": "other"}, *({"ref": value} for value in bad)]:
                    self.assert_error(await client.call_tool("latest", args))
                self.assert_error(await server.call_tool("other", {"ref": FIRST}))
                self.assertEqual(LOG.read_bytes(), b"")
                self.assertFalse(replay.refs)

                expected = b""
                for seq, (ref, public) in enumerate(((FIRST, ok({"pence": 137})), (SECOND, denied())), 1):
                    reply = await client.call_tool("latest", {"ref": ref})
                    self.assertEqual(
                        adapt_result(reply, expected_server=("OrderReadAudit", "1.0")), ok(public)
                    )
                    self.assertEqual(reply.content[0].text.encode(), canonical(public))
                    self.assertEqual(reply.structured_content, public)
                    self.assert_error(await client.call_tool("latest", {"ref": FIRST}))
                    expected += canonical({"ref": ref, "seq": seq, "hits": int(seq == 1)}) + b"\n"
                    self.assertEqual(LOG.read_bytes(), expected)
        self.assertEqual(replay.refs, [FIRST, SECOND])
        self.assertTrue(replay.closed)
        self.assertEqual(replay.threads, [replay.threads[0]] * 4)
        self.assertFalse(replay.threads[0].is_alive())

    async def test_concurrent_ref_does_not_consume_the_next_step(self):
        entered, resume = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()

        class PausedReplay(FakeReplay):
            def next(self, ref):
                loop.call_soon_threadsafe(entered.set)
                if not resume.wait(5):
                    raise TimeoutError
                return super().next(ref)

        with worker.session("demo", PausedReplay) as server:
            first = asyncio.create_task(server.call_tool("latest", {"ref": FIRST}))
            try:
                await asyncio.wait_for(entered.wait(), timeout=3)
                for ref in (FIRST, SECOND):
                    self.assert_error(await server.call_tool("latest", {"ref": ref}))
            finally:
                resume.set()
            self.assertFalse((await first).is_error)
            self.assertFalse((await server.call_tool("latest", {"ref": SECOND})).is_error)
            self.assertEqual(server._replay.refs, [FIRST, SECOND])

    async def test_fault_stops_replay_without_publishing_or_claiming_denial(self):
        detail = {"ref": FIRST, "seq": 1}
        for outcome in (
            RuntimeError("private"),
            (ok({"pence": True}), detail),
            (ok({"pence": 1, "buyer": "private"}), detail),
            ({"status": "denied", "data": {}}, detail),
            (unavailable(), detail),
            (denied(), {**detail, "ref": SECOND}),
            (denied(), {**detail, "seq": True}),
            (denied(), {**detail, "seq": 2}),
        ):
            with (
                self.subTest(outcome=outcome),
                TemporaryDirectory() as tmp,
                chdir(tmp),
                patch.object(FakeReplay, "next", side_effect=[outcome]) as step,
                worker.session("full", FakeReplay) as server,
            ):
                for ref in (FIRST, SECOND):
                    self.assert_error(await server.call_tool("latest", {"ref": ref}))
                step.assert_called_once_with(FIRST)
                self.assertEqual(LOG.read_bytes(), b"")
                self.assertFalse(server.ready)

    async def test_write_failure_never_returns_business_reply(self):
        with worker.session("demo", FakeReplay) as server:
            with patch.object(server._evidence, "write", side_effect=OSError("private")):
                self.assert_error(await server.call_tool("latest", {"ref": FIRST}))
            self.assertFalse(server.ready)
            self.assertEqual(LOG.read_bytes(), b"")

    def test_main_writes_marker_only_after_successful_cleanup(self):
        playback = SimpleNamespace(Replay=FakeReplay)
        self.enterContext(patch.dict(sys.modules, {"integrations.oscar_stdio.playback": playback}))
        for argv in ([], ["other"], ["demo", "full"]):
            self.assertEqual(worker.main(argv), 2)
        self.assertFalse(LOG.exists())
        with patch.object(worker._OrderServer, "run", autospec=True) as run:
            self.assertEqual(worker.main(["demo"]), 0)
            (server,) = run.call_args.args
            self.assertEqual(run.call_args.kwargs, {"transport": "stdio"})
            self.assertTrue(server._evidence.closed)
            self.assertTrue(server._replay.closed)
            self.assertFalse(server._replay.threads[0].is_alive())
            self.assertEqual(CLOSED.read_bytes(), b'{"closed":true}\n')
            self.assertEqual(S_IMODE(CLOSED.stat().st_mode), 0o600)
            LOG.write_bytes(b"existing")
            self.assertEqual(worker.main(["demo"]), 1)
            self.assertEqual(LOG.read_bytes(), b"existing")
            run.assert_called_once()

    def test_main_rejects_shared_directory_and_failed_close(self):
        playback = SimpleNamespace(Replay=FakeReplay)
        with (
            patch.dict(sys.modules, {"integrations.oscar_stdio.playback": playback}),
            patch.object(worker._OrderServer, "run") as run,
            patch.object(FakeReplay, "close", side_effect=RuntimeError("private")),
        ):
            Path.cwd().chmod(0o755)
            self.assertEqual(worker.main(["demo"]), 1)
            self.assertFalse(LOG.exists())
            Path.cwd().chmod(0o700)
            self.assertEqual(worker.main(["demo"]), 1)
            run.assert_called_once()
            self.assertFalse(CLOSED.exists())

    def test_main_omits_marker_after_transport_or_step_failure(self):
        playback = SimpleNamespace(Replay=FakeReplay)
        results = []

        def broken_step(server, transport):
            results.append(asyncio.run(server.call_tool("latest", {"ref": FIRST})))

        for failure in (OSError("private"), broken_step):
            with (
                self.subTest(failure=failure),
                TemporaryDirectory() as tmp,
                chdir(tmp),
                patch.dict(sys.modules, {"integrations.oscar_stdio.playback": playback}),
                patch.object(FakeReplay, "next", side_effect=RuntimeError("private")),
                patch.object(worker._OrderServer, "run", autospec=True, side_effect=failure) as run,
            ):
                self.assertEqual(worker.main(["full"]), 1)
                (server,) = run.call_args.args
                self.assertTrue(server._replay.closed)
                self.assertTrue(server._evidence.closed)
                self.assertFalse(CLOSED.exists())
        (result,) = results
        self.assert_error(result)

    def test_marker_io_failure_removes_only_the_new_file(self):
        playback = SimpleNamespace(Replay=FakeReplay)
        create = worker._private_file

        def faulty_marker(name):
            stream = create(name)
            if name == CLOSED.name:
                self.enterContext(patch.object(stream, "write", side_effect=OSError("disk full")))
            return stream

        with (
            patch.dict(sys.modules, {"integrations.oscar_stdio.playback": playback}),
            patch.object(worker._OrderServer, "run"),
            patch.object(worker, "_private_file", side_effect=faulty_marker),
        ):
            self.assertEqual(worker.main(["demo"]), 1)
            self.assertFalse(CLOSED.exists())
            LOG.unlink()
            CLOSED.write_bytes(b"existing")
            self.assertEqual(worker.main(["demo"]), 1)
            self.assertEqual(CLOSED.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
