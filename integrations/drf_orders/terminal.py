"""Optional last-hop adapter. Only use around a trusted, synchronous, tag-preserving transform."""

import json

from rest_framework.renderers import JSONRenderer

from rowprobekit import selected_row


class TaggedPrice(int):
    """Distinct in memory even when two integer amounts compare equal."""


class LastRewrite:
    def __init__(self):
        self.calls = 0

    def render(self, data, transform):
        self.calls += 1
        self.inputs = tuple(data["results"])
        # Never use the scalar amount, its hash or an id() after garbage collection.
        tagged = [(TaggedPrice(row["pence"]), row) for row in self.inputs]
        tagged_rows = [{**row, "pence": tag} for tag, row in tagged]
        result = transform({**data, "results": tagged_rows})
        self.output = tuple(
            (row["order"], tuple((obj, int(tag)) for tag, obj in tagged if tag is row["pence"]))
            for row in result["results"]
        )
        self.body = JSONRenderer().render(result)
        return self.body

    def sources(self, fields, body):
        """Join tag identity to upstream evidence and check the final response at this boundary."""
        if self.calls != 1 or self.body != body:
            return {}
        expected = tuple((key, pence) for key, pence, _ in fields)
        actual = tuple((row["order"], row["pence"]) for row in self.inputs)
        final = json.loads(body)["results"]
        if actual != expected or len({key for key, _ in actual}) != len(actual):
            return {}
        if len(final) != len(self.output) or len(final) != len(fields):
            return {}
        materialized = tuple((obj, source) for obj, (_, _, source) in zip(self.inputs, fields, strict=True))
        origins = {}
        for (key, charges), item in zip(self.output, final, strict=True):
            if item["order"] != key or key in origins:
                return {}
            bound = selected_row(materialized, charges, rendered=item["pence"], direct=True)
            origins[key] = None if bound is None else bound[0]
        return origins
