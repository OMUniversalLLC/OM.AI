"""Offline browser regression: mocked private gateway, no real account or network."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

html = (Path(__file__).resolve().parents[1] / 'index.html').read_text(encoding='utf-8')
calls = []
months = ['JANUARY','FEBRUARY','MARCH','April','MAY','JUNE','July',' August','September','October','November','December']
tabs = set(months + [x.upper() for x in months] + [' AUGUST','v13_grocery_ledger_snapshot','vendor_open_actions','Mercury_Tasks'])
with sync_playwright() as p:
    options = {'headless': True}
    if os.environ.get('OM_TEST_CHROMIUM'):
        options['executable_path'] = os.environ['OM_TEST_CHROMIUM']
    browser = p.chromium.launch(**options)
    page = browser.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    def route(request):
        url = request.request.url
        if url.startswith('https://om-ai.test/'):
            request.fulfill(status=200, content_type='text/html', body=html)
        elif url.startswith('https://script.google.com/'):
            body = request.request.post_data_json
            calls.append(body)
            result = {'ok': True}
            if body['action'] == 'catalog':
                result.update(books=['monecloud','exports','sales','history25','master'], expires=2000000000000)
            elif body['action'] == 'meta':
                result['sheets'] = [{'properties': {'title': tab, 'lastRow': 0, 'lastColumn': 26, 'gridProperties': {'rowCount': 1000, 'columnCount': 48}}} for tab in tabs]
            else:
                result['values'] = []
            request.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps(result))
        else:
            request.abort()
    page.route('**/*', route)
    page.add_init_script("""localStorage.setItem('omai.cloud.session.v12',JSON.stringify({token:'a'.repeat(64),expires:2000000000000,url:'https://script.google.com/macros/s/AKfycbyHz6mbBRiRDoKXsHICBVX61XiNVyKHA_NzWnFDLSQyqMbNl6vpWz4bW_cSzvFP_8uNfw/exec'}));""")
    page.goto('https://om-ai.test/#overview')
    page.locator('#v14Compare').wait_for()
    page.wait_for_timeout(1000)
    assert not page.locator('#v14Compare').is_checked()
    assert not any(c.get('book') == 'history25' for c in calls), calls
    assert not any(c.get('tab') == 'sync_runs' for c in calls), calls
    assert not page.locator('details.v14-raw').get_attribute('open')
    page.locator('details.v14-raw > summary').click()
    page.wait_for_timeout(500)
    assert any(c.get('tab') == 'vendor_open_actions' and c.get('action') == 'values' for c in calls), calls
    assert not errors, errors
    browser.close()
print('PASS: authenticated overview, optional prior year, hidden-source suppression, expansion-triggered read, no browser errors')
