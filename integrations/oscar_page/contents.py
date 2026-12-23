"""Check the rendered order table independently of Django's in-memory context."""

from html.parser import HTMLParser

from integrations.oscar_orders.business import ensure


class OrderTable(HTMLParser):
    """Only the local, pinned Oscar template. Reject missing and duplicate targets."""

    def __init__(self):
        super().__init__()
        self.found = self.inside = self.in_cell = False
        self.lines = []
        self.links = []
        self.row = None

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        if tag == "a" and "page-link" in classes:
            self.links.append(attr.get("href"))
        if tag == "table":
            ensure(not self.inside, "Unexpected nested order table")
            if "table-striped" in classes:
                ensure(not self.found, "Repeated order table")
                self.found = self.inside = True
        if not self.inside:
            return
        if tag == "tr":
            ensure(self.row is None, "Overlapping rows")
            self.row = []
            self.order_links = []
        if tag == "td":
            ensure(self.row is not None and not self.in_cell, "Invalid table cell")
            self.in_cell = True
            self.row.append("")
        if tag == "a" and self.in_cell:
            ensure(len(self.row) == 1, "Unexpected table link")
            self.order_links.append(attr.get("href"))

    def handle_data(self, data):
        if self.in_cell:
            self.row[-1] += data

    def handle_endtag(self, tag):
        if not self.inside:
            return
        if tag == "td":
            ensure(self.in_cell, "Unexpected cell end")
            self.in_cell = False
        if tag == "tr":
            ensure(not self.in_cell and self.row is not None, "Invalid row end")
            if self.row:
                ensure(len(self.row) == 4 and len(self.order_links) == 1, "Missing columns or link")
                alias, _, amount, _ = (cell.strip() for cell in self.row)
                ensure(self.order_links[0] == f"/accounts/orders/{alias}/", "Wrong order link")
                self.lines.append((alias, amount))
            self.row = None
        if tag == "table":
            ensure(self.row is None and not self.in_cell, "Unclosed order row")
            self.inside = False


def verify_html(response, bills, number, total_pages):
    ensure(response.status == 200 and bills and 1 <= number <= total_pages, "Missing list page")
    parser = OrderTable()
    parser.feed(response.html)
    parser.close()
    expected = [(x["order"], f"£{x['pence'] // 100:,}.{x['pence'] % 100:02d}") for x in bills]
    links = [f"?page={n}" for n in (number - 1, number + 1) if 1 <= n <= total_pages]
    ensure(parser.found and not parser.inside, "No complete order table")
    ensure(parser.lines == expected, "Invoice order, label or total changed")
    ensure(parser.links == links, "Unexpected pagination")
    return len(parser.lines)
