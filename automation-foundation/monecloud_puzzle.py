"""Read-only MoneCloud puzzle navigation discovery."""

import os
import re
import time
from urllib.parse import urlsplit

from monecloud_inventory_v2 import SCAN, STORE_CONTEXT
from monecloud_puzzle_navigation import open_menu
from monecloud_sales_summary import load_sales_summary
from monecloud_sales_extract import validate_sales_extract
from monecloud_sales_extract import extract as extract_summary
from monecloud_daily_sales import load_daily_sales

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
                any(x.is_visible() for x in frame.get_by_text(exact_pattern(tab)).all())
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
        detected = any(x.is_visible() for x in best.get_by_text(exact_pattern(tab)).all())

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

    if not result["tables"] or not result["visibleRows"]:
        print("Report structure: UNVERIFIED - no visible table rows")
        return False
    print("Report structure: VERIFIED")
    return True


def reset_dashboard(page, baseline):
    for tab in page.context.pages:
        if tab not in baseline and not tab.is_closed() and trusted(tab.url):
            tab.close()
    if page.is_closed():
        raise RuntimeError("Original dashboard tab closed")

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


def puzzle_discovery_v6f(page):

    print("PHASE 6F PUZZLE DISCOVERY STARTED")

    context = page.context
    baseline = list(context.pages)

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

    reset_dashboard(page, baseline)

    # GROCERY PURCHASES

    purchases = False

    if open_menu(context, "Grocery"):

        if open_menu(context, "Grocery Purchases"):

            purchases = inspect_report(
                context,
                "Grocery Purchases",
                PURCHASE_TABS,
            )

    reset_dashboard(page, baseline)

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
    print("PHASE 6F FINAL RESULTS")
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
        print("PHASE 6F: STORE SCOPE STILL UNVERIFIED")
        raise RuntimeError("Inventory store scope unresolved")

    print("PHASE 6F: PASSED")


# ==========================================
# PHASE 6H: VERIFIED DIRECT REPORT ROUTES
# ==========================================

VERIFIED_ROUTES = {
    "Store Sales": "/shifts/index",
    "Grocery Sales": "/groceryAudit/index",
    "Grocery Purchases": "/storeExpenses/index",
    "Inventory": "/pricebook/inventory",
}


def direct_route(page, module):

    if module not in VERIFIED_ROUTES:
        raise RuntimeError("Report destination not approved")

    path = VERIFIED_ROUTES[module]

    response = page.goto(
        "https://" + HOST + path,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    if response is None:
        raise RuntimeError("Missing report response")

    print(module, "HTTP status:", response.status)

    if response.status >= 400:
        raise RuntimeError("Report unavailable")

    target = urlsplit(page.url)

    if (
        target.scheme != "https"
        or target.netloc != HOST
        or target.path.rstrip("/") != path
    ):
        raise RuntimeError("Unexpected report redirect")

    if page.locator(
        "input[type=password]:visible"
    ).count():
        raise RuntimeError("Authentication required")

    print(module, "direct route reached: True")


def report_route_valid(page, module):

    target = urlsplit(page.url)

    return (
        not page.is_closed()
        and target.scheme == "https"
        and target.netloc == HOST
        and target.path.rstrip("/")
            == VERIFIED_ROUTES[module]
        and not page.locator(
            "input[type=password]:visible"
        ).count()
    )


def inspect_secondary_report(page, module):

    deadline = time.monotonic() + 20

    while time.monotonic() < deadline:

        if not report_route_valid(page, module):
            raise RuntimeError("Report destination changed")

        table_count = page.locator(
            'table:visible, [role="grid"]:visible'
        ).count()

        if table_count:
            print(module, "visible tables:", table_count)
            print(module, "route discovery: PASSED")
            print(module, "business schema: NOT YET VERIFIED")
            return True

        page.wait_for_timeout(1000)

    print(module, "route discovery: INCONCLUSIVE")

    return False


def puzzle_discovery(page):

    from types import SimpleNamespace

    print("================================")
    print("PHASE 6H DIRECT REPORT DISCOVERY")
    print("================================")

    store = os.environ.get(
        "MONECLOUD_STORE_ID", ""
    ).strip()

    if not store.isascii() or not store.isdigit():
        raise RuntimeError("Invalid store configuration")

    # Restrict inspections to the active report tab.
    active_context = SimpleNamespace(pages=[page])

    account_verified = any(
        account_context(frame, store)
        for frame in frames(active_context)
    )

    print("Account context matched:", account_verified)

    if not account_verified:
        raise RuntimeError("Account context not verified")

    results = {
        "Store Sales": False,
        "Sales Summary Extraction": False,
        "Daily Sales Extraction": False,
        "Grocery Sales": False,
        "Grocery Purchases": False,
        "Inventory Sample": False,
        "Inventory Store Scope": False,
    }

    # 1. STORE SALES

    try:

        direct_route(page, "Store Sales")

        def verify_sales_context():
            if not report_route_valid(page, "Store Sales"):
                raise RuntimeError("Sales destination changed")
            if not any(account_context(frame, store) for frame in frames(active_context)):
                raise RuntimeError("Sales account context unverified")

        results["Store Sales"] = (
            load_sales_summary(page, verify_sales_context)
            and report_route_valid(page, "Store Sales")
        )

        if results["Store Sales"]:
            results["Sales Summary Extraction"] = validate_sales_extract(page, verify_sales_context)
            if results["Sales Summary Extraction"]:
                summary = extract_summary(page, verify_sales_context)
                try:
                    results["Daily Sales Extraction"] = load_daily_sales(page, verify_sales_context, summary)
                except Exception as exc:
                    print("Phase 7B daily extraction error:", type(exc).__name__)

    except Exception as exc:

        print("Store Sales error:", type(exc).__name__)

    # 2. GROCERY PURCHASES

    try:

        direct_route(page, "Grocery Purchases")

        results["Grocery Purchases"] = (
            inspect_report(
                active_context,
                "Grocery Purchases",
                PURCHASE_TABS,
            )
            and report_route_valid(page, "Grocery Purchases")
        )

    except Exception as exc:

        print(
            "Grocery Purchases error:",
            type(exc).__name__,
        )

    # 3. GROCERY SALES

    try:

        direct_route(page, "Grocery Sales")

        results["Grocery Sales"] = (
            inspect_secondary_report(
                page,
                "Grocery Sales",
            )
        )

    except Exception as exc:

        print("Grocery Sales error:", type(exc).__name__)

    # 4. INVENTORY SAMPLE AND STORE SCOPE

    try:

        direct_route(page, "Inventory")

        sample, scope = inspect_inventory_panel(
            active_context,
            store,
        )

        route_ok = report_route_valid(page, "Inventory")

        results["Inventory Sample"] = sample and route_ok
        results["Inventory Store Scope"] = scope and route_ok

    except Exception as exc:

        print("Inventory error:", type(exc).__name__)

    # INDEPENDENT VALIDATION RESULTS

    print("================================")
    print("PHASE 6H FINAL RESULTS")
    print("================================")

    for module, passed in results.items():

        print(
            module,
            ":",
            "PASSED" if passed else "UNVERIFIED",
        )

    print("Raw business records exported: 0")
    print("Business editing controls clicked: 0")
    print("Puzzle clicks performed: 0")

    if not results["Inventory Store Scope"]:

        print(
            "Inventory export status: BLOCKED"
        )

    # Report discovery is independent of inventory.
    # Inventory export remains blocked until verified.

    if not (
        results["Store Sales"]
        and results["Grocery Purchases"]
    ):
        print("PHASE 6H REPORT DISCOVERY: INCOMPLETE")
        raise RuntimeError(
            "Required report structures not verified"
        )

    print("PHASE 6H REPORT DISCOVERY: PASSED")
    print("Full data extraction: NOT YET VERIFIED")
    if not results["Sales Summary Extraction"]:
        print("PHASE 7A EXTRACTION GATE: BLOCKED")
        raise RuntimeError("Core sales extraction not verified")
    print("PHASE 7A EXTRACTION GATE: PASSED")
    if not results["Daily Sales Extraction"]:
        print("PHASE 7B DAILY EXTRACTION GATE: BLOCKED")
        raise RuntimeError("Daily Sales extraction not verified")
    print("PHASE 7B DAILY EXTRACTION GATE: PASSED")
    print("Private synchronization: NOT ENABLED")
