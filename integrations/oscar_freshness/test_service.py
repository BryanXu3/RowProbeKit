"""Run the real cache, history checks and schedules over a tiny local lookup."""

import unittest

from integrations.oscar_freshness import delay, service, study


class Lookup:
    """An independent two-invoice snapshot per buyer, with every read recorded."""

    def __init__(self, entries):
        self.entries = {f"h{i:04d}": item for i, item in enumerate(entries, 1)}
        self.cutoffs = {buyer: item[0] for buyer, item in self.entries.items()}
        self.reads = []

    @property
    def selects(self):
        return len(self.reads)

    def latest(self, buyer, minute):
        self.reads.append((buyer, minute))
        gap, old, new = self.entries[buyer]
        if minute < gap:
            return buyer + "-prev", old
        return buyer + "-last", new


def read(handler, minute, buyer="h0001"):
    return handler({"buyer": buyer, "at": minute})


class TimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        entries = service.windows()
        # Real gaps on either side of the 15-minute expiry, plus a one-minute
        # update where only the source can distinguish the invoices.
        cls.equal = next(row for row in entries if row[0] == 1 and row[1] == row[2])
        cls.early = next(row for row in entries if row[0] == 14 and row[1] != row[2])
        cls.exact = next(row for row in entries if row[0] == 15 and row[1] != row[2])
        cls.long_gap = next(row for row in entries if row[0] > 10080 and row[1] != row[2])
        cls.cases = [cls.equal, cls.early, cls.exact]

    def test_visibility_changes_at_the_invoice_minute(self):
        gap, old, new = self.exact
        table = Lookup([self.exact])
        direct = service.build_handler("direct", table)
        prior, current = read(direct, gap - 1), read(direct, gap)
        self.assertEqual(prior, {"status": "ok", "sources": ["h0001-prev"], "data": {"pence": old}})
        self.assertEqual(current, {"status": "ok", "sources": ["h0001-last"], "data": {"pence": new}})
        self.assertEqual(read(direct, gap), current)
        self.assertEqual(table.selects, 3)

    def test_every_ttl_expires_at_equality_and_hits_do_not_extend_it(self):
        gap = self.long_gap[0]
        for policy, ttl in (("minutes15", 15), ("hour", 60), ("day", 1440), ("week", 10080)):
            with self.subTest(policy=policy):
                table = Lookup([self.long_gap])
                handler = service.build_handler(policy, table)
                first = read(handler, gap - ttl)
                self.assertEqual(read(handler, gap - 1), first)
                self.assertEqual(read(handler, gap)["sources"], ["h0001-last"])
                self.assertEqual(table.reads, [("h0001", gap - ttl), ("h0001", gap)])

                # Start one minute later. The update now precedes expiry.
                handler = service.build_handler(policy, table)
                prior = read(handler, gap - ttl + 1)
                self.assertEqual(read(handler, gap), prior)
                self.assertEqual(read(handler, gap + 1)["sources"], ["h0001-last"])
                self.assertEqual(table.selects, 4)

    def test_each_buyer_receives_only_its_own_refresh(self):
        table = Lookup([self.equal, self.early])
        handler = service.build_handler("refresh", table)
        first = read(handler, 0)
        other = read(handler, 0, "h0002")
        current = read(handler, 1)
        self.assertEqual(first["data"], current["data"])
        self.assertNotEqual(first["sources"], current["sources"])
        self.assertEqual(read(handler, 1, "h0002"), other)
        self.assertEqual(read(handler, 14, "h0002")["sources"], ["h0002-last"])
        self.assertEqual(read(handler, 14), current)
        self.assertEqual(table.reads, [("h0001", 0), ("h0002", 0), ("h0001", 1), ("h0002", 14)])

    def test_delayed_notice_can_be_crossed_between_reads(self):
        for arrival in (6, 7):
            with self.subTest(first_read_after_delivery=arrival):
                table = Lookup([self.equal])
                handler = service.build_handler("minutes15", table, notice=5)
                prior = read(handler, 0)
                self.assertEqual(read(handler, 5), prior)
                self.assertEqual(read(handler, arrival)["sources"], ["h0001-last"])
                self.assertEqual(read(handler, arrival + 1)["sources"], ["h0001-last"])
                self.assertEqual(table.reads, [("h0001", 0), ("h0001", arrival)])

    def test_late_notice_evicts_even_a_fresh_entry(self):
        for notice, reads in ((None, [0, 15, 30]), (5, [0, 15, 20])):
            with self.subTest(notice=notice):
                table = Lookup([self.exact])
                handler = service.build_handler("minutes15", table, notice=notice)
                read(handler, 0)
                for minute in (15, 16, 20, 30):
                    self.assertEqual(read(handler, minute)["sources"], ["h0001-last"])
                self.assertEqual([minute for _, minute in table.reads], reads)

    def test_reject_backwards_time_and_invalid_delivery_delays(self):
        table = Lookup([self.early])
        handler = service.build_handler("unlimited", table)
        first = read(handler, 14)
        with self.assertRaisesRegex(ValueError, "backwards"):
            read(handler, 13)
        self.assertEqual(read(handler, 14), first)
        self.assertEqual(table.selects, 1)
        for bad in (-1, False, 1.5, "5"):
            with self.subTest(delay=bad), self.assertRaises(ValueError):
                service.build_handler("minutes15", table, notice=bad)

    def test_history_replay_distinguishes_wrong_amount_from_wrong_invoice(self):
        result = study.evaluate(self.cases, Lookup(self.cases))
        self.assertEqual(
            (result["accounts"], result["same_amount"], result["overlap_at_one_minute"]), (3, 1, 1)
        )
        ttl = result["policies"]["minutes15"]
        self.assertEqual(ttl["invoices"], {"orders": 2, "amounts": 1, "hidden": 1, "ok": 1})
        self.assertEqual(ttl["edge"], {"orders": 3, "amounts": 2, "hidden": 1, "ok": 0})
        self.assertEqual(ttl["unchanged"], {"orders": 0, "amounts": 0, "hidden": 0, "ok": 3})
        self.assertEqual(result["policies"]["refresh"]["edge"]["orders"], 0)
        for policy, selects in (("direct", 54), ("unlimited", 36), ("minutes15", 38), ("refresh", 48)):
            self.assertEqual(result["costs"][policy], {"calls": 54, "selects": selects})

    def test_notification_replay_counts_hidden_stale_reads_and_extra_lookups(self):
        policies = delay.measure(self.cases, Lookup(self.cases))["policies"]
        for name, selects in (("direct", 60), ("immediate", 48), ("delayed", 46), ("absent", 44)):
            self.assertEqual((policies[name]["calls"], policies[name]["selects"]), (60, selects))
        clean = {"orders": 0, "amounts": 0, "hidden": 0}
        hidden = {"orders": 1, "amounts": 0, "hidden": 1}
        late = {"0": {"orders": 2, "amounts": 1, "hidden": 1}, "1": hidden, "5": clean, "15": clean}
        self.assertEqual(policies["delayed"]["observed"], late)
        self.assertEqual(policies["absent"]["observed"], {**late, "5": hidden})
        for name in ("direct", "immediate"):
            self.assertEqual(policies[name]["observed"], dict.fromkeys(late, clean))


if __name__ == "__main__":
    unittest.main()
