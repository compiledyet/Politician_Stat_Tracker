import io
import zipfile
from datetime import date

import httpx
import pytest

from politician_stat_tracker import finances, senate_trades
from politician_stat_tracker.finances import all_trades, cache_key, sync_house, sync_senate
from politician_stat_tracker.house_trades import (
    ScannedFiling, UnreadableFiling, belongs_to, parse_report,
)
from politician_stat_tracker.net import SyncError
from politician_stat_tracker.senate_trades import SenateSite
from politician_stat_tracker.store import Store

X = {"ID": 25, "Owner": 65, "Asset": 104, "Transaction": 261, "Date": 325, "Notification": 380,
     "Amount": 444, "Cap.": 525}


def make_pdf(*pages):
    """A minimal PDF. Each page is a list of (x, y, size, text), like the Clerk's forms."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for page in pages:
        stream = "\n".join(
            "BT /F1 {} Tf {} {} Td ({}) Tj ET".format(
                size, x, y, text.replace("(", r"\(").replace(")", r"\)").replace("\0", r"\000"))
            for x, y, size, text in page)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
                       f"<< /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{o:010d} 00000 n \n" for o in offsets)
    return (f"{out}xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n"
            f"<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF"
            ).encode("latin-1")


def heads(y):
    return [(x, y, 9.4, name) for name, x in X.items()] + [
        (380, y - 11, 9.4, "Date"), (261, y - 11, 9.4, "Type")]


def trade(y, asset, action="P", owner="", day="05/27/2026", amount="$1,001 - $15,000"):
    cells = [("Asset", asset), ("Transaction", action), ("Date", day),
             ("Notification", "06/02/2026"), ("Amount", amount)]
    if owner:
        cells.insert(0, ("Owner", owner))
    return [(X[name], y, 9, text) for name, text in cells]


def note(y, label, text):
    return [(104, y, 8.5, label), (162, y, 8.5, text)]


FILING_STATUS = "F\0\0\0 S\0\0\0: "
DESCRIPTION = "D\0\0\0\0: "


def report_pdf():
    return make_pdf(
        [(22, 527, 12, "T\0\0\0")] + heads(503)
        + trade(459, "Abbott Laboratories Common", "S (partial)", "JT", amount="$15,001 -")
        + [(104, 449, 9, "Stock (ABT) [ST]"), (444, 449, 9, "$50,000")]
        + note(431, FILING_STATUS, "New") + note(419, DESCRIPTION, "Sold to pay for a house,")
        + [(104, 407, 8.5, "see the attached letter")]
        + trade(380, "Fabrinet Ordinary"),
        # The second trade's name continues at the top of the next page.
        heads(706) + [(104, 680, 9, "Shares (FN) [ST]")]
        + trade(650, "US Treasury Bill [GS]", "S", "SP", amount="$1,234.50")
        + note(630, FILING_STATUS, "Amended")
        + [(22, 600, 12, "I\0\0\0"), (104, 580, 9, "Not a trade")])


def test_house_report():
    trades = parse_report(report_pdf())
    assert [(t["asset"], t["ticker"], t["action"], t["owner"], t["amount"]) for t in trades] == [
        ("Abbott Laboratories Common Stock (ABT) [ST]", "ABT", "Sale (partial)", "Joint",
         "$15,001 - $50,000"),
        ("Fabrinet Ordinary Shares (FN) [ST]", "FN", "Purchase", "Self", "$1,001 - $15,000"),
        ("US Treasury Bill [GS]", "", "Sale", "Spouse", "$1,234.50"),
    ]
    assert trades[0]["note"] == "Sold to pay for a house, see the attached letter"
    assert trades[0]["day"] == "2026-05-27"
    assert [t["status"] for t in trades] == ["New", "", "Amended"]


def test_scans_and_unknown_layouts_are_not_guessed_at():
    with pytest.raises(ScannedFiling):
        parse_report(make_pdf([]))
    for pdf in (
        b"not a pdf",
        make_pdf([(50, 50, 9, "A different form")]),
        make_pdf(heads(503) + trade(459, "Stock", action="Gift")),
        make_pdf(heads(503) + trade(459, "Stock", amount="unknown")),
        make_pdf(heads(503) + trade(459, "Stock", day="02/31/2026")),
    ):
        with pytest.raises(UnreadableFiling) as caught:
            parse_report(pdf)
        assert not isinstance(caught.value, ScannedFiling)


def index_row(last="Fletcher", first="Lizzie", seat="TX07", kind="P", id="1", filed="6/3/2026"):
    return {"Prefix": "", "Last": last, "First": first, "Suffix": "", "FilingType": kind,
            "StateDst": seat, "Year": "2026", "FilingDate": filed, "DocID": id}


def index_zip(*rows):
    lines = ["\t".join(index_row())] + ["\t".join(r.values()) for r in rows]
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("2026FD.txt", "\r\n".join(lines))
    return data.getvalue()


def test_matching_reports_to_members(members):
    fletcher, velazquez = members["TX"], members["NY"]
    assert belongs_to(index_row(), fletcher)
    assert not belongs_to(index_row(last="Green"), fletcher)
    assert not belongs_to(index_row(last=""), fletcher)
    assert not belongs_to(index_row(first="Ann", seat="TX22"), fletcher)  # a namesake
    assert belongs_to(index_row(seat="TX22"), fletcher)  # same person, renumbered district
    assert belongs_to(index_row(last="Velazquez", first="Nydia", seat="NY07"), velazquez)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "tracker.db"


def test_house_sync(db, members):
    asked = []
    archive = index_zip(
        index_row(id="20000001"), index_row(id="9000001"), index_row(id="20000002"),
        index_row(kind="O", id="10000001", filed="8/1/2026"), index_row(kind="X", id="3"),
        index_row(last="Other", id="4"))
    pages = {"2025FD.zip": index_zip(), "2026FD.zip": archive, "20000001.pdf": report_pdf(),
             "9000001.pdf": make_pdf([]), "20000002.pdf": b"damaged"}

    def handle(request):
        name = request.url.path.rsplit("/", 1)[-1]
        asked.append(name)
        return httpx.Response(200, content=pages[name]) if name in pages else httpx.Response(404)

    def run(today):
        client = httpx.Client(transport=httpx.MockTransport(handle))
        sync_house(db, members["TX"], client=client, today=today)
        with Store(db) as store:
            return store.get_cache(cache_key("House", members["TX"]))[1]

    reports = run(date(2026, 12, 21))
    assert {r["id"]: r["state"] for r in reports} == {
        "20000001": "read", "9000001": "scanned", "20000002": "unreadable", "10000001": "link"}
    trades = all_trades(reports)
    assert (len(trades), trades[0]["days"]) == (3, 7)
    assert trades[0]["url"].endswith("/ptr-pdfs/2026/20000001.pdf")

    # Next January has no index yet, and reports already read are not fetched again.
    asked.clear()
    run(date(2027, 1, 5))
    assert sorted(asked) == ["20000002.pdf", "2025FD.zip", "2026FD.zip", "2027FD.zip"]


HOME_PAGE = """<html><body><script>var x = "You must agree"</script><h2>Get Access</h2>
<p>You must agree to the following to be able to search reports.</p><li>for any unlawful
purpose;</li><form id="agreement_form"><input type="checkbox" name="prohibition_agreement"> I
understand the prohibitions.<input type="hidden" name="csrfmiddlewaretoken" value="tok"></form>"""

REPORT_PAGE = """<table><thead><tr><th>#</th><th>Transaction Date</th><th>Owner</th><th>Ticker</th>
<th>Asset Name</th><th>Asset Type</th><th>Type</th><th>Amount</th><th>Comment</th></tr></thead>
<tbody><tr><td>1</td><td>02/03/2026</td><td>Spouse</td><td><a href="#">MSFT</a></td>
<td>Microsoft &amp; Co</td><td>Stock</td><td>Sale (Full)</td><td>$1,001 - $15,000</td><td>--</td>
</tr><tr><td>2</td><td>02/04/2026</td><td>Self</td><td>--</td><td>City bond</td><td>Bond</td>
<td>Purchase</td><td>$15,001 - $50,000</td><td>IRA</td></tr></tbody></table>"""


def found(last, link, title="Periodic Transaction Report", filed="03/01/2026"):
    return ["Maria", last, "Senator", f'<a href="/search/view/{link}/">{title}</a>', filed]


class Senate:
    def __init__(self, trades=(), annual=(), page=REPORT_PAGE):
        self.lists = {"[11]": list(trades), "[7]": list(annual)}
        self.page, self.agreed, self.asked = page, False, []

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request):
        path = request.url.path
        self.asked.append((request.method, path))
        if path == "/search/home/":
            if request.method == "POST":
                form = httpx.QueryParams(request.content.decode())
                assert form["csrfmiddlewaretoken"] == "tok"
                self.agreed = form["prohibition_agreement"] == "1"
                return httpx.Response(200, text="<html>Find Reports</html>")
            return httpx.Response(200, text=HOME_PAGE, headers={"Set-Cookie": "csrftoken=c"})
        assert self.agreed, "asked for reports before agreeing"
        if path == "/search/report/data/":
            form = httpx.QueryParams(request.content.decode())
            assert request.headers["X-CSRFToken"] == "c"
            rows = self.lists[form["report_types"]]
            start = int(form["start"])
            return httpx.Response(200, json={
                "recordsFiltered": len(rows), "data": rows[start:start + 100]})
        return httpx.Response(200, text=self.page)


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(senate_trades, "PAUSE", 0)


def test_statement_is_shown_and_nothing_is_agreed_automatically():
    senate = Senate()
    site = SenateSite(senate.client())
    assert site.statement.startswith("You must agree to the following")
    assert "for any unlawful purpose;" in site.statement
    assert site.agreement == "I understand the prohibitions."
    assert not site.accepted and senate.asked == [("GET", "/search/home/")]


def test_senate_sync(db, members):
    senate = Senate(
        trades=[found("Cantwell", "ptr/a"), found("Cantwell", "paper/b"),
                found("Cantwellson", "ptr/c")],
        annual=[found("Cantwell", "annual/d", "Annual Report for CY 2025", "05/15/2026")])
    site = SenateSite(senate.client())
    site.accept()
    sync_senate(db, members["WA"], site)
    with Store(db) as store:
        reports = store.get_cache(cache_key("Senate", members["WA"]))[1]
    assert {r["id"]: r["state"] for r in reports} == {"a": "read", "b": "scanned", "d": "link"}
    trades = all_trades(reports)
    assert [(t["asset"], t["ticker"], t["action"], t["owner"], t["note"]) for t in trades] == [
        ("Microsoft & Co", "MSFT", "Sale", "Spouse", ""),
        ("City bond", "", "Purchase", "Self", "IRA")]
    assert trades[0]["days"] == 26

    senate.asked.clear()
    sync_senate(db, members["WA"], site)
    assert not any("/view/" in path for _, path in senate.asked)


def test_senate_report_that_looks_different_is_linked_only(db, members):
    senate = Senate([found("Cantwell", "ptr/a")], page=REPORT_PAGE.replace("Spouse", "Trust 7"))
    site = SenateSite(senate.client())
    site.accept()
    sync_senate(db, members["WA"], site)
    with Store(db) as store:
        [report] = store.get_cache(cache_key("Senate", members["WA"]))[1]
    assert (report["state"], report["trades"]) == ("unreadable", [])


def test_senate_refusal_and_changed_site():
    def refuse(request):
        return httpx.Response(403)

    with pytest.raises(SyncError, match="refusing requests"):
        SenateSite(httpx.Client(transport=httpx.MockTransport(refuse)))
    with pytest.raises(SyncError, match="has changed"):
        SenateSite(httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, text="<html>New site</html>"))))


def test_senate_page_instead_of_results_is_explained():
    senate = Senate()
    site = SenateSite(senate.client())
    site.http = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, text=HOME_PAGE)))
    with pytest.raises(SyncError, match="agree to its statement again"):
        site.find_reports("Cantwell", "WA", senate_trades.TRADE_REPORT)
