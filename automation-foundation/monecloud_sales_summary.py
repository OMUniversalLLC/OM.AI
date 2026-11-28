"""Read-only Sales Summary discovery, using user-verified form IDs."""
import os
import re
import time

PANEL = '#summaryPanel'
FORM = '#summaryPanel #searchSummaryForm'
MONTH = FORM + ' #searchSummaryMonth'
YEAR = FORM + ' #searchSummaryYear'

# Only counts and booleans leave the browser, never actual business values.
SUMMARY = r'''panel => {
 const visible=e=>!!e.getClientRects().length && getComputedStyle(e).visibility==='visible';
 const norm=s=>String(s||'').trim().replace(/\s+/g,' ').toLowerCase();
 const labels=new Set(['fuel','grocery','lottery','lottery payout','financial svcs','tax collected','cash transactions','mop - network transactions','mop - other','local credits','local payments','paid in/paid out','scanned sales','scanned items cost','modifier sales','modifier cost','sales-payments','safe loan']);
 const money=s=>/^(?:\(\s*\$?\s*\d[\d,]*(?:\.\d{1,2})?\s*\)|-?\s*\$?\s*\d[\d,]*(?:\.\d{1,2})?)$/.test(String(s||'').trim());
 const found=new Set();let rows=0;
 for(const row of panel.querySelectorAll('table tr,[role=row]')){
   if(!visible(row))continue;
   const cells=Array.from(row.children).filter(c=>visible(c)&&c.matches('td,th,[role=cell],[role=gridcell]'));
   if(cells.length<2)continue;
   const label=norm(cells[0].innerText);
   if(labels.has(label)&&cells.slice(1).some(c=>money(c.innerText))){found.add(label);rows++;}
 }
 return {tables:Array.from(panel.querySelectorAll('table')).filter(visible).length, rows, distinctLabels:found.size, salesCategories:['fuel','grocery','lottery'].filter(x=>found.has(x)).length, payments:['cash transactions','mop - network transactions','mop - other','local credits','local payments','paid in/paid out'].filter(x=>found.has(x)).length};
}'''


def unique_visible(locator):
    return locator.count()==1 and locator.is_visible()


def counts(page):
    panel=page.locator(PANEL)
    if not unique_visible(panel):return None
    return panel.evaluate(SUMMARY)


def valid(r):
    # Require actual named Sales and Payments rows, not a layout table or filter labels.
    return bool(r and r['salesCategories']>=2 and r['payments']>=1 and r['distinctLabels']>=3)


def query_control(page):
    form=page.locator(FORM)
    if not unique_visible(form):return None
    button=form.get_by_role('button',name=re.compile(r'^Get\s+Results$',re.I)).and_(form.locator('button[type=button]'))
    if not unique_visible(button) or not button.is_enabled():return None
    # User confirmed these filter IDs. Do not change the existing date selection.
    for selector in (MONTH,YEAR):
        select=page.locator(selector)
        if not unique_visible(select) or not select.is_enabled():return None
        if not select.evaluate("e => e.tagName==='SELECT' && e.selectedOptions.length===1 && !!e.value && !e.selectedOptions[0].disabled"):
            return None
    return button


def load_sales_summary(page, verify, initial_seconds=12, result_seconds=45):
    print('PHASE 6H SALES SUMMARY STARTED',flush=True)
    def wait(seconds):
        end=time.monotonic()+seconds
        while True:
            verify()
            r=counts(page)
            if valid(r):
                for k,v in r.items():print(f'Sales summary {k}: {v}',flush=True)
                return True
            if time.monotonic()>=end:return False
            page.wait_for_timeout(500)
    if wait(initial_seconds):
        print('Sales query: preloaded named result rows verified',flush=True)
        return True
    verify()
    button=query_control(page)
    print('Sales summary exact query control:',bool(button),flush=True)
    if button is None:
        print('PHASE 6H: BLOCKED - exact panel, form, filters or query control unverified',flush=True)
        return False
    try:
        button.click(trial=True,timeout=10000)
    except Exception as exc:
        print('Sales query actionability:',type(exc).__name__,flush=True)
        return False
    verify()
    button=query_control(page)
    if button is None:return False
    # Only the native type=button Get Results in the verified form.
    button.click(timeout=10000)
    print('Sales query Get Results clicked: 1',flush=True)
    ok=wait(result_seconds)
    print('PHASE 6H SALES SUMMARY:', 'NAMED ROWS VERIFIED' if ok else 'BLOCKED - named results not verified',flush=True)
    print('Raw sales records exported: 0',flush=True)
    return ok


def self_test():
    from playwright.sync_api import sync_playwright
    opts={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):opts['executable_path']=os.environ['OM_TEST_CHROMIUM']
    html='''<div id="summaryPanel"><form id="searchSummaryForm"><select id="searchSummaryMonth"><option value="11">November</option></select><select id="searchSummaryYear"><option value="2026">2026</option></select><button type="button" onclick="document.getElementById('results').innerHTML=window.rows">Get Results</button></form><div id="results"></div></div><div hidden><form id="searchDayForm"><button type="button" onclick="window.wrong=true">Get Results</button></form></div><button type="button" onclick="window.wrong=true">Get Results</button>'''
    rows='<table><tr><td>Fuel</td><td>$1.25</td></tr><tr><td>Grocery</td><td>($2.50)</td></tr></table><table><tr><td>Cash Transactions</td><td>$3.00</td></tr></table>'
    with sync_playwright() as p:
        browser=p.chromium.launch(**opts)
        try:
            page=browser.new_page()
            verify=lambda: None
            def setup():
                page.set_content(html);page.evaluate('(rows)=>{window.rows=rows;window.wrong=false}',rows)
            setup();assert query_control(page) is not None;assert not valid(counts(page));assert load_sales_summary(page,verify,0,2);assert not page.evaluate('window.wrong')
            setup();page.locator('#searchSummaryForm').evaluate("e=>e.insertAdjacentHTML('beforeend','<button type=button>Get Results</button>')");assert query_control(page) is None
            setup();page.locator('#summaryPanel').evaluate("e=>e.hidden=true");assert query_control(page) is None;assert counts(page) is None
            setup();page.locator('#searchSummaryYear').evaluate('e=>e.disabled=true');assert query_control(page) is None
            setup();page.locator('#results').evaluate("e=>e.innerHTML='<table><tr><td>Total</td><td>$1.00</td></tr></table>'");assert not valid(counts(page))
            setup();page.locator('#results').evaluate('(e,rows)=>e.innerHTML=rows',rows);assert load_sales_summary(page,verify,0,0)
            setup();page.locator('#results').evaluate('(e,rows)=>e.innerHTML=rows',rows);page.locator('#results').evaluate('e=>e.hidden=true');assert not valid(counts(page))
            print('Sales Summary synthetic tests passed: seven cases.',flush=True)
        finally:browser.close()

if __name__=='__main__':self_test()
