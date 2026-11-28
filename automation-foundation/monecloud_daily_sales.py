"""Phase 7B: validate original daily table in memory. Never print financial values."""
import os
import re
import time
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlsplit
from monecloud_sales_extract import cents, period

PANEL = '#dailySearchPanel'
FORM = PANEL + ' #searchDayForm'
TABLE = PANEL + ' #dayResultsTable'
HEADERS = ('date','fuel vol','fuel','grocery','lottery','lottery payouts','financial','non fuel','tax','total','mop/ebt','local credits','local payments','paid in/out','cash drop','atm drop','difference','report')
FIELDS = ('business_date','fuel_volume','fuel_sales','grocery_sales','lottery_sales','lottery_payouts','financial_services','non_fuel_sales','tax_collected','total_sales','mop_ebt','local_credits','local_payments','paid_in_out','cash_drop','atm_drop','difference','report')
CORE = {'fuel_sales','grocery_sales','lottery_sales','lottery_payouts','financial_services','tax_collected','total_sales'}
SCAN = r'''t => {
 const vis=e=>!!e.getClientRects().length && getComputedStyle(e).visibility==='visible' && !e.closest('[hidden],[aria-hidden=true]');
 const txt=e=>String(e.textContent||'').trim().replace(/\s+/g,' ');
 const headers=Array.from(t.tHead?.rows||[]).map(r=>Array.from(r.cells).map(c=>({text:txt(c).toLowerCase(),span:c.colSpan,rs:c.rowSpan})));
 const wrapper=t.closest('.dataTables_wrapper');
 const clones=wrapper?Array.from(wrapper.querySelectorAll('table.DTFC_Cloned')).filter(x=>x.tBodies.length&&Array.from(x.tBodies).some(b=>b.rows.length)).length:0;
 const rows=Array.from(t.tBodies).flatMap(b=>Array.from(b.rows)).filter(vis).map(r=>({cells:Array.from(r.cells).slice(0,17).map(txt),width:r.cells.length,spans:Array.from(r.cells).some(c=>c.colSpan!==1||c.rowSpan!==1)}));
 const footer=Array.from(t.tFoot?.rows||[]).map(r=>Array.from(r.cells).map(txt));
 return {headers,rows,clones,footer};
}'''

def unique_visible(loc):
    return loc.count()==1 and loc.is_visible()

def read_period(page):
    vals=[]
    for name in ('Month','Year'):
        loc=page.locator(FORM+' #searchDay'+name)
        if not unique_visible(loc) or not loc.is_enabled():return None
        val=loc.evaluate("e=>e.tagName==='SELECT'&&e.selectedOptions.length===1&&!e.selectedOptions[0].disabled?e.selectedOptions[0].textContent.trim():null")
        if not val:return None
        vals.append(val)
    return period(*vals)

def parse_date(value):
    value=value.strip()
    for fmt in ('%m/%d/%Y','%m/%d/%y','%Y-%m-%d','%m-%d-%Y','%d-%b-%Y','%b %d, %Y','%B %d, %Y','%m/%d/%Y %a','%a %m/%d/%Y','%a, %m/%d/%Y'):
        try:return datetime.strptime(value,fmt).date().isoformat()
        except ValueError:pass
    raise ValueError('Unsupported date')

def volume(s):
    s=s.strip()
    if not re.fullmatch(r'-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,6})?',s):raise ValueError('Invalid fuel volume')
    return str(Decimal(s.replace(',','')))

def normalize(raw, selected):
    matches=[r for r in raw['headers'] if len(r)==18 and tuple(c['text'] for c in r)==HEADERS and all(c['span']==c['rs']==1 for c in r)]
    # No positional fallback without a verified full header on the original table.
    schema=bool(matches) and all(len(r)!=18 or tuple(c['text'] for c in r)==HEADERS for r in raw['headers'])
    records=[];dates=set();invalid=0;duplicates=0;outside=0;blank=0
    if schema:
        for row in raw['rows']:
            if row['width']!=18 or row['spans'] or len(row['cells'])!=17:
                invalid+=1;continue
            try:
                values=row['cells'];d=parse_date(values[0]);record={'business_date':d}
                for field,value in zip(FIELDS[1:-1],values[1:]):
                    if not value.strip():
                        if field in CORE or field=='fuel_volume':raise ValueError('Missing core field')
                        record[field]=None;blank+=1
                    else:record[field]=volume(value) if field=='fuel_volume' else cents(value)
                if d in dates:duplicates+=1;continue
                dates.add(d)
                if selected is None or d[:7]!=selected:outside+=1;continue
                records.append(record)
            except (ValueError,IndexError,ArithmeticError):invalid+=1
    totals={k:sum(r[k] for r in records) for k in CORE if records and all(r[k] is not None for r in records)}
    missing_dates=0
    if dates:
        ds=sorted(dates);missing_dates=(datetime.fromisoformat(ds[-1])-datetime.fromisoformat(ds[0])).days+1-len(ds)
    ok=schema and bool(records) and not (invalid or duplicates or outside)
    return dict(schema=schema,records=records,invalid=invalid,duplicates=duplicates,outside=outside,blank=blank,clones=raw['clones'],gaps=missing_dates,totals=totals,period=selected,ok=ok)

def read(page,verify):
    verify();t=page.locator(TABLE)
    if not unique_visible(t):return None
    selected=read_period(page)
    raw=t.evaluate(SCAN);verify()
    if read_period(page)!=selected:return None
    return normalize(raw,selected)

def open_daily(page,verify):
    verify()
    if unique_visible(page.locator(PANEL)):return True
    tabs=page.locator('a,button[type=button],[role=tab]').filter(has_text=re.compile(r'^\s*Sales\s*-\s*Day\s*$',re.I))
    candidates=[x for x in tabs.all() if x.is_visible() and x.is_enabled()]
    print('Phase 7B daily tab candidates:',len(candidates),flush=True)
    if len(candidates)!=1:return False
    tab=candidates[0]
    href=tab.get_attribute('href')
    if href and href not in ('#','#dailySearchPanel','javascript:;','javascript:void(0)','javascript:void(0);'):
        return False
    tab.click(trial=True,timeout=10000);verify()
    candidates=[x for x in tabs.all() if x.is_visible() and x.is_enabled()]
    if len(candidates)!=1 or candidates[0].get_attribute('href')!=href:return False
    candidates[0].click(timeout=10000)
    page.locator(PANEL).wait_for(state='visible',timeout=15000)
    verify();return unique_visible(page.locator(PANEL))

def query_control(page):
    if not unique_visible(page.locator(FORM)) or not read_period(page):return None
    b=page.locator(FORM).get_by_role('button',name=re.compile(r'^Get\s+Results$',re.I)).and_(page.locator(FORM+' button[type=button]'))
    return b if unique_visible(b) and b.is_enabled() else None

def compare(result,summary):
    # The summary report period itself remains unverified: diagnostic comparison only.
    if not result['ok'] or not summary or summary.get('selected_filter_period')!=result['period']:return 'UNAVAILABLE',0,0
    if summary.get('missing') or summary.get('duplicates') or summary.get('invalid'):return 'UNAVAILABLE',0,0
    mapping={'fuel_sales':'fuel','grocery_sales':'grocery','lottery_sales':'lottery','lottery_payouts':'lottery payout','financial_services':'financial svcs','tax_collected':'tax collected'}
    values={r['metric']:r['amount_cents'] for r in summary['records'] if r['group']=='sales'}
    checks=[result['totals'][k]==values[v] for k,v in mapping.items() if k in result['totals'] and v in values]
    if 'total_sales' in result['totals'] and 'sales' in summary.get('totals',{}):checks.append(result['totals']['total_sales']==summary['totals']['sales'])
    return ('PROVISIONAL_MATCH' if checks and all(checks) else 'PROVISIONAL_DIFFERENCE' if checks else 'UNAVAILABLE',len(checks),sum(checks))

def load_daily_sales(page,verify,summary=None,initial_seconds=15,result_seconds=45):
    print('PHASE 7B DAILY SALES STARTED',flush=True)
    if not open_daily(page,verify):print('Phase 7B daily tab: BLOCKED',flush=True);return False
    selected=read_period(page)
    if not selected:print('Phase 7B filter period: UNVERIFIED',flush=True);return False
    def wait(seconds):
        end=time.monotonic()+seconds
        while True:
            verify();r=read(page,verify)
            if r and r['ok'] and r['period']==selected:return r
            if time.monotonic()>=end:return r
            page.wait_for_timeout(500)
    r=wait(initial_seconds)
    if not r or not r['ok'] or r['period']!=selected:
        b=query_control(page)
        print('Phase 7B exact Get Results control:',bool(b),flush=True)
        if b is None:return False
        b.click(trial=True,timeout=10000);verify();b=query_control(page)
        if b is None or read_period(page)!=selected:return False
        b.click(timeout=10000);print('Phase 7B report query clicked: 1',flush=True)
        r=wait(result_seconds)
    if not r:return False
    print('Phase 7B verified header:',r['schema'],flush=True)
    print('Phase 7B normalized daily rows:',len(r['records']),flush=True)
    print('Phase 7B populated clone tables excluded:',r['clones'],flush=True)
    for k in ('invalid','duplicates','outside','blank','gaps'):print('Phase 7B '+k+':',r[k],flush=True)
    ok=r['ok'] and r['period']==selected
    print('Phase 7B row dates match selected month:',ok,flush=True)
    status,n,matched=compare(r,summary) if ok else ('UNAVAILABLE',0,0)
    print('Phase 7B summary comparison:',status,flush=True)
    print('Phase 7B summary metrics compared:',n,flush=True)
    print('Phase 7B summary metrics matched:',matched,flush=True)
    print('Phase 7B full month completeness: NOT VERIFIED',flush=True)
    print('Phase 7B raw records exported: 0',flush=True)
    print('PHASE 7B DAILY EXTRACTION:', 'PASSED' if ok else 'BLOCKED',flush=True)
    return ok

def self_test():
    from playwright.sync_api import sync_playwright
    opts={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):opts['executable_path']=os.environ['OM_TEST_CHROMIUM']
    h='<thead><tr>'+''.join('<th>'+x+'</th>' for x in HEADERS)+'</tr></thead>'
    vals=['11/01/2026','123.456','$100.00','$60.00','$30.00','($10.00)','$2.00','$82.00','$8.00','$190.00','$120.00','$8.00','$5.00','$1.00','$50.00','$0.00','($12.00)','Report']
    row='<tr>'+''.join('<td>'+v+'</td>' for v in vals)+'</tr>'
    table='<div class="dataTables_wrapper"><table id="dayResultsTable">'+h+'<tbody>'+row+'</tbody></table><table class="DTFC_Cloned"><tbody>'+row+'</tbody></table><table class="DTFC_Cloned"><tbody>'+row+'</tbody></table></div>'
    html='<div id="dailySearchPanel"><form id="searchDayForm"><select id="searchDayMonth"><option>November</option></select><select id="searchDayYear"><option>2026</option></select><button type="button" onclick="document.getElementById(\'results\').innerHTML=window.rows">Get Results</button></form><div id="results"></div></div><button type="button">Get Results</button>'
    with sync_playwright() as p:
        browser=p.chromium.launch(**opts)
        try:
            page=browser.new_page();verify=lambda:None
            def setup(markup=table):
                page.set_content(html);page.evaluate('(x)=>{window.rows=x;document.getElementById("results").innerHTML=x}',markup)
            setup();r=read(page,verify);assert r['ok'] and len(r['records'])==1 and r['clones']==2 and r['records'][0]['lottery_payouts']==-1000 and r['records'][0]['fuel_volume']=='123.456'
            setup(table.replace(row,row+row,1));assert read(page,verify)['duplicates']==1
            setup(table.replace('11/01/2026','10/01/2026',1));assert read(page,verify)['outside']==1
            setup(table.replace('<th>grocery</th>','<th>unknown</th>',1));assert not read(page,verify)['schema']
            setup(table.replace('$100.00','bad',1));assert read(page,verify)['invalid']==1
            setup(table.replace('<td>$60.00</td>','<td></td>',1));assert read(page,verify)['invalid']==1
            setup();page.locator('#results').evaluate('e=>e.innerHTML=""');assert load_daily_sales(page,verify,None,0,2)
            setup();page.locator('#searchDayForm').evaluate("e=>e.insertAdjacentHTML('beforeend','<button type=button>Get Results</button>')");assert query_control(page) is None
            setup();page.locator('#dailySearchPanel').evaluate('e=>e.hidden=true');assert read(page,verify) is None
            setup();r=read(page,verify);s={'selected_filter_period':'2026-11','records':[{'group':'sales','metric':'fuel','amount_cents':10000}],'totals':{'sales':19000}};assert compare(r,s)==('PROVISIONAL_MATCH',2,2);s['totals']['sales']=1;assert compare(r,s)==('PROVISIONAL_DIFFERENCE',2,1)
            print('Phase 7B synthetic tests passed: 10 groups.',flush=True)
        finally:browser.close()

if __name__=='__main__':self_test()
