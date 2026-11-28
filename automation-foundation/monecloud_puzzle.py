"""Read-only MoneCloud puzzle navigation discovery."""

import os
import re
import time
from urllib.parse import urlsplit

from monecloud_inventory_v2 import SCAN, STORE_CONTEXT

HOST = "monecloud.aboveo.com"
HOME = "https://" + HOST + "/user/puzzleMainPage"

SALES_TABS = [
    "Sales - Summary",
    "Sales - Day",
    "Sales - Shifts",
    "Sales - Current Shift",
    "Cash Drop",
]

PURCHASE_TABS = [
    "Grocery - Purchases Summary",
    "Grocery - Vendor Orders",
    "Grocery - Purchases Ledger",
    "Items - Cost Updates",
    "Dead Inventory",
    "Vendor Codes",
]

ALLOWED_NAVIGATION = {
    "Grocery",
    "Grocery Purchases",
    "Inventory",
    "Store Sales",
}


def trusted(url):
    target = urlsplit(url)
    return target.scheme == "https" and target.netloc == HOST


def frames(context):
    for page in context.pages:
        if page.is_closed() or not trusted(page.url):
            continue

        for frame in page.frames:
            if trusted(frame.url):
                yield frame


def exact_pattern(label):
    words = label.split()
    return re.compile(
        r"^\s*" + r"\s+".join(map(re.escape, words)) + r"\s*$",
        re.I,
    )


def candidates(context, label):
    found = []

    for frame in frames(context):
        locator = frame.get_by_text(
            exact_pattern(label)
        )

        for item in locator.all():
            if item.is_visible():
                found.append(item)

        if not locator.count():
            locator = frame.get_by_role(
                "link",
                name=exact_pattern(label),
            )

            for item in locator.all():
                if item.is_visible():
                    found.append(item)

    return found


def open_menu(context, label, timeout=15):

    if label not in ALLOWED_NAVIGATION:
        raise RuntimeError("Navigation not approved")

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        found = candidates(context, label)

        if len(found) > 1:
            print("Ambiguous navigation:", label)
            return False

        if len(found) == 1:

            try:
                found[0].click(timeout=5000)

                print("Navigation opened:", label)
                return True

            except Exception:
                print("Navigation click failed:", label)
                return False

        time.sleep(0.5)

    print("Navigation not identified:", label)
    return False


def account_context(frame, store):

    return frame.evaluate(
        r"""store => {
            const visible = e =>
                e.getClientRects().length > 0 &&
                getComputedStyle(e).visibility === "visible";

            const prefix = store + "@";

            return Array.from(
                document.querySelectorAll(
                    "a, span, label, div"
                )
            ).some(e => {
                if (!visible(e) || e.children.length)
                    return false;

                const t = (e.innerText || "").trim();

                return t.length < 150 &&
                    t.toLowerCase().startsWith(prefix);
            });
        }""",
        store,
    )


def inspect_report(context, label, tabs):

    deadline = time.monotonic() + 25
    best = None
    best_count = 0

    while time.monotonic() < deadline:

        for frame in frames(context):

            count = sum(
                frame.get_by_text(
                    exact_pattern(tab)
                ).count() > 0
                for tab in tabs
            )

            if count > best_count:
                best = frame
                best_count = count

        if best_count >= 2:
            break

        time.sleep(0.5)

    print("Report:", label)
    print("Known report tabs matched:", best_count)

    if best is None or best_count < 2:
        print("Report structure: UNVERIFIED")
        return False

    for tab in tabs:
        detected = best.get_by_text(
            exact_pattern(tab)
        ).count() > 0

        print(
            "Tab", tab,
            ":", "DETECTED" if detected else "NOT DETECTED"
        )

    result = best.evaluate(
        r"""() => {
            const vis=e=>e.getClientRects().length>0 &&
                getComputedStyle(e).visibility==="visible";

            const tables=Array.from(
                document.querySelectorAll("table")
            ).filter(vis);

            const rows=tables.flatMap(t=>
                Array.from(t.tBodies)
                    .flatMap(b=>Array.from(b.rows))
                    .filter(vis)
            );

            return {
                tables:tables.length,
                visibleRows:rows.length,
                dropdowns:Array.from(
                    document.querySelectorAll("select")
                ).filter(vis).length
            };
        }"""
    )

    for key, value in result.items():
        print("Report structure", key, ":", value)

    print(
        "Get Results controls:",
        best.get_by_text(
            exact_pattern("Get Results")
        ).count(),
    )

    print("Report structure: VERIFIED")
    return True


def reset_dashboard(page):

    response = page.goto(
        HOME,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    if (
        response is None
        or response.status >= 400
        or not trusted(page.url)
    ):
        raise RuntimeError("Dashboard unavailable")

    page.wait_for_timeout(2500)


def inspect_inventory_panel(context, store):

    deadline = time.monotonic() + 30

    best = None
    result = None

    while time.monotonic() < deadline:

        matches = []

        for frame in frames(context):

            r = frame.evaluate(SCAN)

            if r["matched"] > 0:
                matches.append((frame, r))

        if len(matches) == 1:

            best, result = matches[0]

            if result["sampled"] > 0:
                break

        elif len(matches) > 1:

            print("Inventory frames ambiguous")
            return False, False

        time.sleep(1)

    if best is None or result is None:
        print("Inventory panel: NOT VERIFIED")
        return False, False

    for key, value in result.items():
        print("Inventory", key, ":", value)

    scope = best.evaluate(STORE_CONTEXT, store)

    for key, value in scope.items():
        print("Store scope", key, ":", value)

    store_verified = (
        scope["nativeSelected"]
        + scope["customSelected"]
        + scope["explicitReportScope"]
    ) > 0

    store_verified = (
        store_verified
        and not scope["otherStoreSelected"]
        and not scope["globalCatalogLabels"]
    )

    valid = (
        result["populated"] == 1
        and result["sampled"] > 0
        and result["complete"] == result["sampled"]
    )

    print("Inventory sample valid:", valid)
    print("Inventory store scope verified:", store_verified)

    return valid, store_verified


def puzzle_discovery(page):

    print("PHASE 6E PUZZLE DISCOVERY STARTED")

    context = page.context

    store = os.environ.get(
        "MONECLOUD_STORE_ID", ""
    ).strip()

    if not store.isascii() or not store.isdigit():
        raise RuntimeError("Invalid store configuration")

    account_verified = any(
        account_context(frame, store)
        for frame in frames(context)
    )

    print("Account context matched:", account_verified)

    # STORE SALES

    sales = False

    if open_menu(context, "Store Sales"):
        sales = inspect_report(
            context, "Store Sales", SALES_TABS
        )

    reset_dashboard(page)

    # GROCERY PURCHASES

    purchases = False

    if open_menu(context, "Grocery"):

        if open_menu(context, "Grocery Purchases"):

            purchases = inspect_report(
                context,
                "Grocery Purchases",
                PURCHASE_TABS,
            )

    reset_dashboard(page)

    # INVENTORY THROUGH PUZZLE MENU

    inventory = False
    store_verified = False

    if open_menu(context, "Grocery"):

        if open_menu(context, "Inventory"):

            inventory, store_verified = (
                inspect_inventory_panel(
                    context, store
                )
            )

    print("================================")
    print("PHASE 6E FINAL RESULTS")
    print("Sales report verified:", sales)
    print("Purchase report verified:", purchases)
    print("Inventory sample verified:", inventory)
    print("Inventory store verified:", store_verified)
    print("Raw business records exported: 0")
    print("Report editing controls clicked: 0")
    print("================================")

    if not sales or not purchases or not inventory:
        raise RuntimeError("Report navigation incomplete")

    if not store_verified:
        print("PHASE 6E: STORE SCOPE STILL UNVERIFIED")
        raise RuntimeError("Inventory store scope unresolved")

    print("PHASE 6E: PASSED")
