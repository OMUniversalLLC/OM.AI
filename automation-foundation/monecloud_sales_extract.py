"""Phase 7A: in-memory financial extraction. Never log or persist source values."""
import os
import re
from decimal import Decimal

SALES = ('fuel','grocery','lottery','lottery payout','financial svcs','tax collected')
PAYMENTS = ('cash transactions','mop - network transactions','mop - other','local credits','local payments','paid in/paid out')
OPTIONAL = ('scanned sales','scanned items cost','modifier sales','modifier cost','sales-payments','safe loan')
# Only direct cells of visible rows, never nested layout tables or hidden clones.
SCAN = r'''panel => {
 const vis=e=>!!e.getClientRects().length && getComputedStyle(e).visibility==='visible' && !e.closest('[hidden],[aria-hidden=true]');
 const norm=s=>String(s||'').replace(/\s+/g,' ').trim().toLowerCase();
 const sales=new Set(['fuel','grocery','lottery','lottery payout','financial svcs','tax collected']);
 const pay=new Set(['cash transactions','mop - network transactions','mop - other','local credits','local payments','paid in/paid out']);
 const extra=new Set(['scanned sales','scanned items cost','modifier sales','modifier cost','sales-payments','safe loan']);
 const tables=Array.from(panel.querySelectorAll('table')).filter(vis);
 const nodes=[];const data=[];const totals=[];
 for(const t of tables){
   const rows=Array.from(t.rows).filter(r=>vis(r)&&r.closest('table')===t);
   for(const r of rows){
     const cells=Array.from(r.cells).filter(vis);
     if(cells.length<2||cells.some(c=>c.querySelector('table,select,button,input,textarea')))continue;
     const v=cells.map(c=>c.innerText.trim());const label=norm(v[0]);
     let group=null;
     // Fuel/Grocery also occur in Discounts. Only accept Sales' 3-column rows.
     if(sales.has(label)&&v.length===3)group='sales';
     if(label==='tax collected'&&v.length===2)group='sales';
     if(pay.has(label)&&v.length===2)group='payments';
     if(extra.has(label)&&v.length===2)group='metrics';
     if(group){data.push({group,label,cells:v.slice(1)});nodes.push({node:t,group});}
     if(label==='total'&&v.length<=3)totals.push({node:t,cells:v});
   }
 }
 // A footer may be a separate table. Associate only via an ancestor containing
 // exactly one core group and one total; never use adjacency or arithmetic guessing.
 const totalCandidates={sales:[],payments:[]};
 for(const item of totals){
   for(let e=item.node;e&&e!==panel;e=e.parentElement){
     const groups=new Set(nodes.filter(n=>e.contains(n.node)).map(n=>n.group));
     if(groups.size===0)continue;
     if(groups.size!==1||!['sales','payments'].includes([...groups][0]))break;
     const local=totals.filter(x=>e.contains(x.node));
     if(local.length!==1)break;
     totalCandidates[[...groups][0]].push(item.cells.at(-1));break;
   }
 }
 const selection=id=>{const e=panel.querySelectorAll(id);return e.length===1&&vis(e[0])&&e[0].selectedOptions.length===1?e[0].selectedOptions[0].textContent.trim():null;};
 return {data,totals:totalCandidates,month:selection('#searchSummaryMonth'),year:selection('#searchSummaryYear')};
}'''
MONEY = re.compile(r'^(?P<sign>-)?\$?\s*(?P<number>(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?)$')
MONTHS = {m:i for i,m in enumerate(('january','february','march','april','may','june','july','august','september','october','november','december'),1)}

def cents(text):
    t=text.strip();paren=t.startswith('(') and t.endswith(')')
    if paren:t=t[1:-1].strip()
    m=MONEY.fullmatch(t)
    if not m or (paren and m['sign']):raise ValueError('Invalid money format')
    n=int(Decimal(m['number'].replace(',',''))*100)
    return -n if paren or m['sign'] else n

def quantity(t):
    t=t.strip()
    if not t:return None
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:,\d{3})+)',t):raise ValueError('Invalid count')
    return int(t.replace(',',''))

def period(month,year):
    s=(month or '').lower();y=year or ''
    m=MONTHS.get(s) or next((n for k,n in MONTHS.items() if k[:3]==s),None)
    if not m and s.isdigit() and 1<=int(s)<=12:m=int(s)
    if not m or not re.fullmatch(r'20\d{2}',y):return None
    return f'{y}-{m:02d}'

def normalize(raw):
    records={};duplicates=0;invalid=0
    for row in raw['data']:
        group,label,values=row['group'],row['label'],row['cells'];key=(group,label)
        if key in records:duplicates+=1;continue
        try:
            value=cents(values[-1]);count=quantity(values[0]) if group=='sales' and len(values)==2 else None
            records[key]={'group':group,'metric':label,'amount_cents':value,'count':count}
        except (ValueError,IndexError):invalid+=1
    required={('sales',x) for x in SALES}|{('payments',x) for x in PAYMENTS}
    missing=len(required-records.keys())
    totals={}
    for group in ('sales','payments'):
        values=raw['totals'][group]
        if len(values)==1:
            try:totals[group]=cents(values[0])
            except ValueError:pass
    s=sum(records[k]['amount_cents'] for k in required if k[0]=='sales' and k in records)
    p=sum(records[k]['amount_cents'] for k in required if k[0]=='payments' and k in records)
    lp=records.get(('payments','local payments'),{}).get('amount_cents',0)
    # Compare two explicit conventions; do not overwrite the source sign.
    sales_check='UNAVAILABLE' if 'sales' not in totals or missing else ('MATCH' if s==totals['sales'] else 'DIFFERENCE')
    payment_check='UNAVAILABLE'
    if 'payments' in totals and not missing:
        payment_check=('SIGNED_SUM_MATCH' if p==totals['payments'] else 'LOCAL_PAYMENTS_SUBTRACT_MATCH' if lp>0 and p-2*lp==totals['payments'] else 'DIFFERENCE')
    diff=records.get(('metrics','sales-payments'))
    difference_check='UNAVAILABLE'
    if diff and len(totals)==2:
        d=diff['amount_cents'];delta=totals['payments']-totals['sales']
        difference_check='PAYMENTS_MINUS_SALES_MATCH' if d==delta else 'SALES_MINUS_PAYMENTS_MATCH' if d==-delta else 'DIFFERENCE'
    selected_period=period(raw['month'],raw['year'])
    return {'records':list(records.values()),'totals':totals,'selected_filter_period':selected_period,'missing':missing,'duplicates':duplicates,'invalid':invalid,'sales_check':sales_check,'payment_check':payment_check,'difference_check':difference_check}

def extract(page,verify):
    verify();panel=page.locator('#summaryPanel')
    if panel.count()!=1 or not panel.is_visible():raise RuntimeError('Summary panel not verified')
    raw=panel.evaluate(SCAN);verify()
    return normalize(raw)

def validate_sales_extract(page,verify):
    print('PHASE 7A SALES EXTRACTION STARTED',flush=True)
    result=extract(page,verify)
    print('Phase 7A normalized rows:',len(result['records']),flush=True)
    print('Phase 7A missing core rows:',result['missing'],flush=True)
    print('Phase 7A duplicate labels:',result['duplicates'],flush=True)
    print('Phase 7A invalid rows:',result['invalid'],flush=True)
    print('Phase 7A selected filter period recognized:',bool(result['selected_filter_period']),flush=True)
    print('Phase 7A report period independently verified: False',flush=True)
    print('Phase 7A attributable reported totals:',len(result['totals']),flush=True)
    for k in ('sales_check','payment_check','difference_check'):print('Phase 7A '+k+':',result[k],flush=True)
    print('Phase 7A raw financial values exported: 0',flush=True)
    ok=not (result['missing'] or result['duplicates'] or result['invalid']) and bool(result['selected_filter_period'])
    print('PHASE 7A CORE EXTRACTION:', 'PASSED' if ok else 'BLOCKED',flush=True)
    # No upload yet: even a valid extraction does not prove store scope or result date.
    print('Phase 7A external sync: NOT ENABLED',flush=True)
    return ok

def self_test():
    from playwright.sync_api import sync_playwright
    opts={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):opts['executable_path']=os.environ['OM_TEST_CHROMIUM']
    def tr(label,*cells):return '<tr>'+''.join('<td>'+x+'</td>' for x in (label,*cells))+'</tr>'
    sales=''.join(tr(x,'2' if x!='tax collected' else '',v) for x,v in zip(SALES,('$100.00','$60.00','$30.00','($10.00)','$2.00','$8.00')))
    payments=''.join(tr(x,v) for x,v in zip(PAYMENTS,('$50.00','$120.00','$4.00','$8.00','$5.00','$1.00')))
    html='<div id="summaryPanel"><select id="searchSummaryMonth"><option>November</option></select><select id="searchSummaryYear"><option>2026</option></select><div id="sales"><table>'+sales+'</table><table>'+tr('Total','$190.00')+'</table></div><div id="pay"><table>'+payments+tr('Total','$178.00')+'</table></div><table>'+tr('Fuel','$99.00')+tr('Grocery','$99.00')+tr('Sales-Payments','($12.00)')+'</table><div hidden><table>'+sales+'</table></div></div>'
    with sync_playwright() as p:
        browser=p.chromium.launch(**opts)
        try:
            page=browser.new_page();verify=lambda:None
            page.set_content(html);r=extract(page,verify)
            assert not r['missing'] and not r['duplicates'] and not r['invalid']
            assert r['sales_check']=='MATCH' and r['payment_check']=='LOCAL_PAYMENTS_SUBTRACT_MATCH' and r['difference_check']=='PAYMENTS_MINUS_SALES_MATCH'
            assert r['selected_filter_period']=='2026-11' and len(r['records'])==13
            assert next(x for x in r['records'] if x['metric']=='lottery payout')['amount_cents']==-1000
            page.set_content(html.replace('$178.00','$188.00'));assert extract(page,verify)['payment_check']=='SIGNED_SUM_MATCH'
            page.set_content(html.replace('$190.00','$191.00'));assert extract(page,verify)['sales_check']=='DIFFERENCE'
            page.set_content(html.replace(sales,sales+tr('Fuel','1','$2.00'),1));assert extract(page,verify)['duplicates']==1
            page.set_content(html.replace('$100.00','bad',1));assert extract(page,verify)['invalid']==1
            page.set_content(html.replace(tr('fuel','2','$100.00'),'',1));assert extract(page,verify)['missing']==1
            page.set_content(html.replace('November','Select Month'));assert extract(page,verify)['selected_filter_period'] is None
            page.set_content(html.replace(tr('Total','$190.00'),tr('Total','$190.00')+tr('Total','$190.00'),1));assert extract(page,verify)['sales_check']=='UNAVAILABLE'
            assert cents('($1,234.56)')==-123456 and cents('$0.00')==0
            for t in ('1,2.00','( -$2.00 )','1.234','--5'):
                try:cents(t)
                except ValueError:continue
                raise AssertionError('Malformed amount accepted')
            print('Phase 7A synthetic extraction tests passed: 9 groups of checks.',flush=True)
        finally:browser.close()

if __name__=='__main__':self_test()
