"""Protected WIE: structural metadata only; encrypted catalog, no raw financial records."""
import argparse, json, os, re, time, hashlib, base64, secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

HOST='monecloud.aboveo.com'
HOME='/user/puzzleMainPage'
LOGIN='https://www.mostedge.com/login'
# Confirmed from the signed-in navigation diagnostic. No administrative routes.
APPROVED=(HOME,'/shifts/index','/groceryAudit/index','/storeExpenses/index','/pricebook/inventory','/lottery/index','/fuelAudit/fuelMargins','/fuelAudit/fuelPumpPrices','/fuelAudit/ustReadings','/groceryAudit/atmCashDrops','/groceryAudit/bankReconcilation','/groceryAudit/financialsIndex','/shifts/posTransactions','/storeExpenses/purchaseindex','/taxSummary/accountingSummary','/taxSummary/monthlyInvoicesMain','/taxSummary/monthlyTaxSummary')
DENY=re.compile(r'logout|signout|delete|remove|save|update|edit|create|insert|submit|approve|cancel|reset|export|download|admin|setup|pending|pospush',re.I)

def path_only(url):
    try:
        u=urlsplit(url)
        if u.scheme!='https' or u.netloc!=HOST or u.query or u.fragment: return None
        if not re.fullmatch(r'/[A-Za-z][A-Za-z/_-]{0,100}',u.path):return None
        return u.path.rstrip('/') or '/'
    except ValueError:return None

def observed_endpoint(url):
    try:
        u=urlsplit(url)
        return path_only('https://'+u.netloc+u.path) if u.scheme=='https' else None
    except ValueError:return None

SCAN=r'''() => {
 const visible=e=>!!e.getClientRects().length && getComputedStyle(e).visibility==='visible';
 const label=s=>String(s||'').trim().replace(/\s+/g,' ').replace(/\$\s*[\d,.]+/g,'[amount]').replace(/\b\d{4,}\b/g,'[number]').replace(/\S+@\S+/g,'[email]').slice(0,100);
 const ident=s=>/^[A-Za-z_][A-Za-z0-9_-]{0,79}$/.test(String(s||''))?s:'';
 const typ=s=>{s=String(s||'').trim();if(!s)return 'empty';if(/^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$|^\d{4}-\d{2}-\d{2}$/.test(s))return 'date';if(/\$/.test(s))return 'currency';if(/%/.test(s))return 'percent';if(/^\(?-?[\d,.]+\)?$/.test(s))return 'number';return 'text';};
 const route=e=>{try{const u=new URL(e.getAttribute('href')||'',document.baseURI);if(!e.getAttribute('href')||u.origin!=='https://monecloud.aboveo.com'||u.search||u.hash||!/^\/[A-Za-z][A-Za-z/_-]{0,100}$/.test(u.pathname))return '';return u.pathname;}catch{return '';}};
 const controls=Array.from(document.querySelectorAll('a,button,area,input[type=button],input[type=submit],[role=button],[role=tab]')).filter(e=>!e.closest('tbody,tfoot,[role=gridcell]')).slice(0,1500).map(e=>({tag:e.tagName,id:ident(e.id),label:label(e.getAttribute('aria-label')||e.getAttribute('title')||e.getAttribute('alt')||((e.tagName==='INPUT')?e.value:e.innerText)),visible:visible(e),disabled:!!e.disabled,path:route(e),targetPanel:ident((e.getAttribute('aria-controls')||e.getAttribute('data-target')||e.getAttribute('href')||'').replace(/^#/,'')),form:ident(e.closest('form')?.id),panel:ident(e.closest('.tab-pane,[role=tabpanel]')?.id)}));
 const forms=Array.from(document.querySelectorAll('form')).slice(0,100).map(e=>({id:ident(e.id),visible:visible(e),method:(e.method||'get').toUpperCase(),fields:Array.from(e.querySelectorAll('input,select,textarea')).filter(x=>x.type!=='hidden'&&x.type!=='password').slice(0,100).map(x=>({id:ident(x.id),name:ident(x.name),type:x.type,visible:visible(x),optionCount:x.tagName==='SELECT'?x.options.length:null}))}));
 const tables=Array.from(document.querySelectorAll('table,[role=grid]')).slice(0,150).map(e=>{const rows=Array.from(e.tBodies||[]).flatMap(b=>Array.from(b.rows));const header=Array.from(e.tHead?.rows||[]).map(r=>Array.from(r.cells).map(c=>({label:label(c.textContent),span:c.colSpan,rowspan:c.rowSpan})));return {id:ident(e.id),visible:visible(e),clone:e.classList.contains('DTFC_Cloned')||!!e.closest('.dataTables_scrollHead,.dataTables_scrollFoot,.DTFC_LeftWrapper,.DTFC_RightWrapper'),wrapper:ident(e.closest('.dataTables_wrapper')?.id),panel:ident(e.closest('.tab-pane,[role=tabpanel]')?.id),headers:header,rowCount:rows.length,visibleRows:rows.filter(visible).length,columnCounts:[...new Set(rows.map(r=>r.cells.length))],sampleTypes:rows.slice(0,3).map(r=>Array.from(r.cells).map(c=>typ(c.innerText)))};});
 return {controls,forms,tables,frames:document.querySelectorAll('iframe').length};
}'''

# User-confirmed tab targets. The engine never activates a generic button or query.

def scan_page(page):
    result=[]
    for frame in page.frames:
        if not observed_endpoint(frame.url):continue
        try:result.append({'path':observed_endpoint(frame.url),'schema':frame.evaluate(SCAN)})
        except Exception as exc:result.append({'path':observed_endpoint(frame.url),'status':type(exc).__name__})
    return result

def account_ok(page,store):
    return page.evaluate('''store=>Array.from(document.querySelectorAll('a,span,label,div')).some(e=>!e.children.length&&e.getClientRects().length&&(e.innerText||'').trim().startsWith(store+'@'))''',store)

def open_report(page,path,approved):
    if path not in approved or DENY.search(path):return 'blocked'
    response=page.goto('https://'+HOST+path,wait_until='domcontentloaded',timeout=30000)
    if not response or response.status>=400 or observed_endpoint(page.url)!=path:return 'unverified'
    page.wait_for_timeout(6500)
    if page.locator('input[type=password]:visible').count():return 'authentication_required'
    return 'reached'

def safe_write(root,name,obj):
    p=root/name
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf-8')
    tmp.replace(p)

def summarize(pages):
    out={}
    for p in pages:
        for f in p.get('frames',[]):
            if 'schema' not in f:continue
            for t in f['schema']['tables']:
                if t['clone'] or not t['visible'] or not t['headers']:continue
                if re.search(r'password|credential|login',t['id'],re.I):continue
                anon=hashlib.sha256(json.dumps(t['headers'],sort_keys=True).encode()).hexdigest()[:16]
                key=p['path']+'#'+(t['id'] or 'header-'+anon)
                out[key]=hashlib.sha256(json.dumps({'headers':t['headers'],'columns':t['columnCounts']},sort_keys=True).encode()).hexdigest()
    return out


AAD=b'OM-AI-WIE-CATALOG-V2'
def oaep():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=AAD)
def seal(report,public):
    key=secrets.token_bytes(32); nonce=secrets.token_bytes(12)
    pub=serialization.load_pem_public_key(public)
    if not isinstance(pub,rsa.RSAPublicKey) or pub.key_size<3072:raise RuntimeError('Invalid encryption public key')
    raw=json.dumps(report,ensure_ascii=False,separators=(',',':')).encode()
    return json.dumps({'version':2,'key':base64.b64encode(pub.encrypt(key,oaep())).decode(),'nonce':base64.b64encode(nonce).decode(),'ciphertext':base64.b64encode(AESGCM(key).encrypt(nonce,raw,AAD)).decode()})
def unseal(blob,private):
    e=json.loads(blob)
    if e['version']!=2:raise RuntimeError('Unknown catalog version')
    priv=serialization.load_pem_private_key(private,password=None)
    key=priv.decrypt(base64.b64decode(e['key'],validate=True),oaep())
    return json.loads(AESGCM(key).decrypt(base64.b64decode(e['nonce'],validate=True),base64.b64decode(e['ciphertext'],validate=True),AAD))
def keygen(private,public):
    private.parent.mkdir(parents=True,exist_ok=True)
    if not private.exists():
        k=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        with private.open('xb') as f:f.write(k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        if os.name!='nt':private.chmod(0o600)
    k=serialization.load_pem_private_key(private.read_bytes(),password=None)
    public.write_bytes(k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))

def login(ctx,store):
    user=os.environ.get('MONECLOUD_USERNAME');pw=os.environ.get('MONECLOUD_PASSWORD')
    if not user or not pw or os.environ.get('MONECLOUD_ENABLED','').lower()!='true' or os.environ.get('AUTOMATION_MODE')!='READ_ONLY':raise RuntimeError('Protected login configuration missing')
    if not re.fullmatch(r'[0-9]{5,12}',store):raise RuntimeError('Invalid store configuration')
    page=ctx.new_page();r=page.goto(LOGIN,wait_until='domcontentloaded',timeout=60000)
    def trusted_login():
        u=urlsplit(page.url);return u.scheme=='https' and u.netloc=='www.mostedge.com' and u.path.rstrip('/')=='/login'
    if not r or r.status>=400 or not trusted_login():raise RuntimeError('Unexpected login route')
    u=page.locator('input[name="username"]:visible');p=page.locator('input[name="password"]:visible');b=page.locator('button:has-text("LOG IN"):visible')
    for x in (u,p,b):
        x.wait_for(state='visible',timeout=15000)
        if x.count()!=1:raise RuntimeError('Login control not unique')
    if not trusted_login():raise RuntimeError('Login destination changed')
    u.fill(user)
    if not trusted_login():raise RuntimeError('Login destination changed')
    p.fill(pw)
    if not trusted_login():raise RuntimeError('Login destination changed')
    b.click(timeout=15000)
    deadline=time.monotonic()+75
    while time.monotonic()<deadline:
        candidates=[]
        for tab in ctx.pages:
            if not tab.is_closed() and observed_endpoint(tab.url)==HOME:
                try:
                    if not tab.locator('input[type=password]:visible').count() and account_ok(tab,store):candidates.append(tab)
                except Exception:pass
        if len(candidates)==1:
            print('WIE authenticated account verified: True',flush=True);return candidates[0]
        if len(candidates)>1:raise RuntimeError('Multiple authenticated dashboard tabs')
        # sync Playwright wait even if the original login tab closed
        active=next((t for t in ctx.pages if not t.is_closed()),None)
        if active:active.wait_for_timeout(700)
        else:break
    raise RuntimeError('Expected dashboard/account not verified; MFA or redirect may require review')

# Narrowly scoped exceptions for report requests observed in the first audit.
REPORT_POSTS={
    '/shifts/index':'/shifts/getSummary',
    '/groceryAudit/index':'/groceryAudit/auditSearch',
    '/storeExpenses/index':'/storeExpenses/getExpensesSummary',
    '/pricebook/inventory':'/pricebook/inventorySummary',
    '/lottery/index':'/cloudLottery/getLotterySales',
    '/fuelAudit/fuelMargins':'/fuelAudit/searchAudit',
    '/fuelAudit/fuelPumpPrices':'/fuelAudit/fuelPrices',
    '/fuelAudit/ustReadings':'/fuelAudit/searchTankReadings',
    '/groceryAudit/atmCashDrops':'/shifts/searchAtmDrops',
    '/groceryAudit/bankReconcilation':'/groceryAudit/getBankReconsilation',
    '/groceryAudit/financialsIndex':'/groceryAudit/auditFinancials',
    '/shifts/posTransactions':'/shifts/searchTransactionSummary',
    '/storeExpenses/purchaseindex':'/storeExpenses/getExpensesSummary_new',
    '/taxSummary/accountingSummary':'/taxSummary/getAccountantSummary',
    '/taxSummary/monthlyTaxSummary':'/taxSummary/getMonthlyTaxSummary',
    '/taxSummary/monthlyInvoicesMain':'/user/monthlyInvoices',
}
def permit_report_post(method, url, resource, navigation, origin_page):
    if method!='POST' or navigation or resource not in ('xhr','fetch'):
        return False
    target=path_only(url)
    return bool(target and REPORT_POSTS.get(path_only(origin_page))==target)


# V4 reviewed report tabs, discovered in the encrypted V3 catalog.
TAB_MAP = {'/shifts/index': {'summaryPanel': 'Sales - Summary', 'dailySearchPanel': 'Sales - Day', 'dailyShiftsPanel': 'Sales - Shifts', 'bankDropNewPanel': 'Cash Drop'}, '/lottery/index': {'shiftLottoCountTab': 'Lottery - Shift Sales', 'inventoryAudit': 'Lottery - Instant Games', 'lotteryExpenses': 'Lottery - EFT'}, '/fuelAudit/fuelMargins': {'fuelMarginPanel': 'Fuel Margins'}, '/fuelAudit/fuelPumpPrices': {'pumpPrices': 'Pump Prices'}, '/fuelAudit/ustReadings': {'tankReadingPanel': 'UST Readings', 'scannedReportsPanel': 'CSLD Test Reports'}, '/groceryAudit/atmCashDrops': {'auditAtmPanel': 'ATM Cash Drops', 'cashDropPanel': 'Cash Drops'}, '/groceryAudit/bankReconcilation': {'auditAtmPanel': 'Banking'}, '/groceryAudit/financialsIndex': {'auditSalesPanel': 'Financial- Sales Summary', 'auditSettlementsPanel': 'Audit Financial Services - Settlements', 'auditCheckPanel': 'Check Cashing'}, '/shifts/posTransactions': {'transactionPanel': 'Transactions', 'voidItemsPanel': 'Void Items', 'priceDiffItemsPanel': 'Price Difference Items'}, '/storeExpenses/purchaseindex': {'summaryPanel': 'Operating Expenses - Summary', 'transactionsPanel': 'Operating Expenses - Ledger'}, '/taxSummary/accountingSummary': {'summarySearchPanel': 'Accountant Report Summary', 'Accountpanel': 'Accountant Report Day Wise', 'moneBalanceSheet': 'Balance sheet'}, '/taxSummary/monthlyInvoicesMain': {'monthlyInvoicePanel': 'Monthly Invoices'}, '/taxSummary/monthlyTaxSummary': {'summarySearchPanel': 'Income Statement', 'transactionsPanel': 'Payments Statement'}}
ACCOUNT_EVIDENCE = r"""store => {
 const visible=e=>!!e.getClientRects().length && getComputedStyle(e).visibility==='visible';
 const norm=s=>String(s||'').trim().replace(/\s+/g,' ');
 const leaves=[...document.querySelectorAll('a,span,label,div')].filter(e=>!e.children.length&&visible(e));
 const ids=new Set();
 for(const e of leaves){const m=norm(e.innerText).match(/^(\d{5,12})@[^\s@]+$/);if(m)ids.add(m[1]);}
 const names=[...document.querySelectorAll('[id="loginUserInfo_location"],[id="loginUserInfo_location_mobile"]')].filter(visible).map(e=>norm(e.innerText)).filter(Boolean);
 return {exact:ids.has(store),conflict:[...ids].some(x=>x!==store),names:[...new Set(names)],headers:names.length};
}"""

def evidence(page,store,company=None):
    exact=False;conflict=False;names=set();headers=0
    for f in page.frames:
        if not observed_endpoint(f.url):continue
        try:
            x=f.evaluate(ACCOUNT_EVIDENCE,store);exact|=x['exact'];conflict|=x['conflict'];names.update(x['names']);headers+=x['headers']
        except Exception:continue
    if conflict or (company and names and names!={company}):status='conflicting_context'
    elif exact:status='account_verified'
    elif company and names=={company}:status='company_header_only'
    else:status='account_context_unverified'
    return status,names,headers


def tab_control(page,panel,label):
    # Only exact, visible anchors with an actual tab-navigation marker and exact local target.
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*',panel):return None
    selectors=f'a[href="#{panel}"],a[data-target="#{panel}"],a[aria-controls="{panel}"]'
    loc=page.locator(selectors).filter(has_text=re.compile(r'^\s*'+re.escape(label)+r'\s*$'))
    if loc.count()!=1 or not loc.is_visible() or not loc.is_enabled():return None
    ok=loc.evaluate("""e=>{const h=e.getAttribute('href');return (!h||h.startsWith('#'))&&(e.getAttribute('data-toggle')==='tab'||e.getAttribute('data-bs-toggle')==='tab'||e.getAttribute('role')==='tab')&&!e.hasAttribute('download')&&!e.hasAttribute('onclick')&&!e.closest('form,tbody,tfoot');}""")
    return loc if ok else None


def inspect_tabs(page,path,store,company):
    results=[]
    for panel,label in TAB_MAP.get(path,{}).items():
        rec={'panel':panel,'label':label,'status':'unverified','frames':[]}
        try:
            state,_,_=evidence(page,store,company)
            if observed_endpoint(page.url)!=path or state!='account_verified':rec['status']='account_not_verified';results.append(rec);break
            target=page.locator('#'+panel)
            if target.count()!=1:rec['status']='panel_missing_or_ambiguous'
            elif target.is_visible():rec['status']='already_visible'
            else:
                control=tab_control(page,panel,label)
                if control is None:rec['status']='tab_control_unverified'
                else:
                    control.click(trial=True,timeout=3000)
                    control=tab_control(page,panel,label)
                    if control is None:raise RuntimeError('Tab changed')
                    control.click(timeout=3000)
                    target.wait_for(state='visible',timeout=5000)
                    page.wait_for_timeout(1800)
                    rec['status']='activated'
            if rec['status'] in ('activated','already_visible'):
                state,_,_=evidence(page,store,company)
                if observed_endpoint(page.url)!=path or state!='account_verified':rec['status']='context_changed'
                else:rec['frames']=scan_page(page)
        except Exception as exc:rec['status']=type(exc).__name__
        results.append(rec)
    return results


def dictionary(pages):
    out={}
    for p in pages:
        snapshots=[('',p.get('frames',[]))]+[(t['panel'],t.get('frames',[])) for t in p.get('tabs',[])]
        for active,frames in snapshots:
            for f in frames:
                s=f.get('schema',{})
                for t in s.get('tables',[]):
                    if t['clone'] or not t['visible'] or not t['headers'] or re.search(r'password|credential|login',t['id'],re.I):continue
                    if active and t['panel'] and t['panel']!=active:continue
                    labels=[c['label'] for row in t['headers'] for c in row if c['label']]
                    if not labels:continue
                    anon=hashlib.sha256(json.dumps(t['headers'],sort_keys=True).encode()).hexdigest()[:16]
                    key=p['path']+'#'+(t['panel'] or active or '_')+'#'+(t['id'] or 'header-'+anon)
                    rec={'source_page':p['path'],'panel':t['panel'] or active,'table_id':t['id'],'headers':t['headers'],'column_counts':t['columnCounts'],'sample_types':t['sampleTypes'],'visible_rows':t['visibleRows'],'account_evidence':p.get('account_evidence','unverified'),'data_validation':'NOT_VERIFIED','store_scope':'NOT_VERIFIED','primary_key':'NOT_VERIFIED','filter_candidates':[{'form':x['id'],'fields':x['fields']} for x in s.get('forms',[]) if x['visible'] and x['id'] not in ('mapForm','attachmentForm') and not re.search(r'add|save|edit|password',x['id'],re.I)]}
                    if key not in out or rec['visible_rows']>out[key]['visible_rows']:out[key]=rec
    return out

def catalog(ctx,page,store):
    approved=set(APPROVED); requests=set(); blocked=set(); pages=[]
    state,names,_=evidence(page,store)
    if state!='account_verified':raise RuntimeError('Dashboard identity not verified')
    company=next(iter(names)) if len(names)==1 else None
    def gate(route):
        req=route.request;path=observed_endpoint(req.url)
        try: origin=req.frame.url
        except Exception: origin=''
        if permit_report_post(req.method,req.url,req.resource_type,req.is_navigation_request(),origin):
            route.continue_();return
        if req.method not in ('GET','HEAD','OPTIONS') or (req.is_navigation_request() and path_only(req.url) not in approved) or (req.resource_type in ('xhr','fetch') and not path) or (path and DENY.search(path)):
            blocked.add((req.method,path or '[unclassified]', observed_endpoint(origin) or '[unclassified]',req.resource_type));route.abort();return
        route.continue_()
    def response(r):
        path=observed_endpoint(r.url)
        if path and r.request.resource_type in ('xhr','fetch','document'):
            try: origin=observed_endpoint(r.request.frame.url) or '[unclassified]'
            except Exception: origin='[unclassified]'
            requests.add((r.request.method,path,r.status,r.request.resource_type,origin))
    ctx.route('**/*',gate);ctx.on('response',response)
    # Snapshot authenticated dashboard before reloading; inspect only exact allowlisted pages.
    for path in APPROVED:
        try:
            status='reached' if path==HOME and observed_endpoint(page.url)==HOME else open_report(page,path,approved)
            rec={'path':path,'status':status,'frames':[]}
            if status=='reached':
                deadline=time.monotonic()+8
                state,names,headers=evidence(page,store,company)
                while state not in ('account_verified','conflicting_context') and time.monotonic()<deadline:
                    page.wait_for_timeout(500);state,names,headers=evidence(page,store,company)
                rec['account_context_verified']=state=='account_verified'
                rec['account_evidence']=state
                rec['identity_diagnostics']={'visible_location_headers':headers,'company_header_matches':bool(company and names=={company})}
                if state=='account_verified' and observed_endpoint(page.url)==path:
                    rec['frames']=scan_page(page)
                    rec['tabs']=inspect_tabs(page,path,store,company)
                else:rec['status']=state
            pages.append(rec)
        except Exception as exc:pages.append({'path':path,'status':type(exc).__name__,'frames':[]})
    links={c['path'] for rec in pages for f in rec['frames'] for c in f.get('schema',{}).get('controls',[]) if c['path']}
    candidates=sorted(x for x in links if x not in approved and not DENY.search(x));data_dictionary=dictionary(pages);index={k:hashlib.sha256(json.dumps({'headers':v['headers'],'columns':v['column_counts']},sort_keys=True).encode()).hexdigest() for k,v in data_dictionary.items()}
    report={'created_utc':datetime.now(timezone.utc).isoformat(),'mode':'protected_structural_discovery_v4','engine_version':4,'run_id':os.environ.get('GITHUB_RUN_ID',''),'commit':os.environ.get('GITHUB_SHA',''),'data_dictionary':data_dictionary,'pages':pages,'unvisited_candidates':candidates,'excluded_action_routes':sorted(x for x in links if DENY.search(x)),'observed_requests':[dict(method=m,path=p,status=s,resource=t,origin=o) for m,p,s,t,o in sorted(requests)],'blocked_requests':[dict(method=m,path=p,origin=o,resource=t) for m,p,o,t in sorted(blocked)],'schema_index':index,'limitations':['Only approved static routes and exact reviewed report tab anchors; no generic query or editing controls clicked.','Only 16 previously observed, page-bound report POST patterns are allowed (11 originating page pairs inferred from the V3 catalog); all other non-GET/HEAD/OPTIONS and unknown navigation blocked. Report semantics are inferred from UI behavior, not server implementation.','Account context is not independent report scope.','No raw financial records intentionally captured. Structural labels and route metadata are private.','Backend database storage is not directly observable.']}
    print('WIE approved routes:',len(approved),flush=True);print('WIE account-verified pages:',sum(x['status']=='reached' for x in pages),flush=True);print('WIE candidate routes:',len(candidates),flush=True);print('WIE indexed tables:',len(index),flush=True);print('WIE blocked request patterns:',len(blocked),flush=True)
    print('WIE V4 report tabs inspected:',sum(len(p.get('tabs',[])) for p in pages),flush=True)
    print('WIE V4 populated dictionary tables:',sum(v['visible_rows']>0 for v in data_dictionary.values()),flush=True)
    print('WIE V4 dictionary entries:',len(data_dictionary),flush=True)
    return report

def cloud(public,out):
    store=os.environ.get('MONECLOUD_STORE_ID','').strip()
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            ctx=browser.new_context(accept_downloads=False,service_workers='block')
            page=login(ctx,store);report=catalog(ctx,page,store)
            out.parent.mkdir(parents=True,exist_ok=True);out.write_text(seal(report,public.read_bytes()),encoding='utf-8')
            print('WIE encrypted catalog saved: True',flush=True)
            print('WIE full website coverage: NOT VERIFIED',flush=True)
            print('WIE financial records exported: 0',flush=True)
        finally:browser.close()

def local_report(blob,private,root):
    report=unseal(blob.read_text(encoding='utf-8'),private.read_bytes());root.mkdir(parents=True,exist_ok=True)
    index=report['schema_index'];old={};prior=root/'schema_index.json'
    if prior.exists():old=json.loads(prior.read_text(encoding='utf-8'))
    report['changes']={'baseline_exists':bool(old),'new':sorted(index.keys()-old.keys()),'changed':sorted(k for k in index.keys()&old.keys() if index[k]!=old[k]),'not_seen':sorted(old.keys()-index.keys())}
    safe_write(root,'audit_latest.json',report);safe_write(root,'schema_index.json',index)
    safe_write(root,'master_data_dictionary.json',report.get('data_dictionary',{}))
    (root/'candidate_routes.txt').write_text('\n'.join(report['unvisited_candidates'])+'\n',encoding='utf-8')
    lines=['# OM AI private website catalog','','| Route | Status | Controls | Forms | Tables |','|---|---|---:|---:|---:|']
    for rec in report['pages']:
        schemas=[f['schema'] for f in rec['frames'] if 'schema' in f]
        lines.append('| '+rec['path']+' | '+rec['status']+' | '+' | '.join(str(sum(len(x[k]) for x in schemas)) for k in ('controls','forms','tables'))+' |')
    lines+=['','## Report tabs','', '| Route | Tab | Status |','|---|---|---|']
    for p in report['pages']:
        for t in p.get('tabs',[]):lines.append('| '+p['path']+' | '+t['label']+' | '+t['status']+' |')
    lines+=['','## Candidate routes']+['- `'+x+'`' for x in report['unvisited_candidates']]+['','## Limitations']+['- '+x for x in report['limitations']]
    (root/'audit_latest.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');print('Private catalog saved locally.')

def selftest():
    assert path_only('https://'+HOST+'/shifts/index')=='/shifts/index'
    assert path_only('https://'+HOST+'/shifts/index?secret=x') is None
    assert path_only('https://other.test/shifts/index') is None
    assert path_only('https://'+HOST+'/report/123') is None
    assert DENY.search('/admin/update')
    base='https://'+HOST
    for origin,target in REPORT_POSTS.items():
        assert permit_report_post('POST',base+target,'xhr',False,base+origin)
        assert not permit_report_post('POST',base+target,'document',True,base+origin)
        assert not permit_report_post('POST',base+target+'?x=1','xhr',False,base+origin)
        assert not permit_report_post('POST',base+target,'xhr',False,base+HOME)
        assert not permit_report_post('POST','https://other.test'+target,'xhr',False,base+origin)
    assert not permit_report_post('POST',base+'/shifts/save','xhr',False,base+'/shifts/index')
    print('WIE V4 request policy tests passed.')
    opts={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):opts['executable_path']=os.environ['OM_TEST_CHROMIUM']
    with sync_playwright() as p:
        b=p.chromium.launch(**opts)
        try:
            page=b.new_page();page.set_content('''<a href="https://monecloud.aboveo.com/shifts/index">Sales</a><a href="https://monecloud.aboveo.com/shifts/index?token=secret">Bad</a><form id="search"><input name="user" value="secret"><input type="password" value="secret"><select id="month"><option>January</option></select></form><table id="dayResultsTable"><thead><tr><th>Date</th><th>Sales</th></tr></thead><tbody><tr><td>11/01/2026</td><td>$123.45</td></tr></tbody></table><table class="DTFC_Cloned"><tbody><tr><td>11/01/2026</td></tr></tbody></table>''')
            r=page.evaluate(SCAN);raw=json.dumps(r);assert 'secret' not in raw and '123.45' not in raw and '11/01/2026' not in raw
            assert r['controls'][0]['path']=='/shifts/index' and r['controls'][1]['path']==''
            assert r['tables'][0]['sampleTypes']==[['date','currency']] and r['tables'][1]['clone']
            assert r['forms'][0]['fields'][1]['optionCount']==1
            assert len(summarize([{'path':'/shifts/index','frames':[{'schema':r}]}]))==1
            page.locator('#dayResultsTable').evaluate('e=>e.hidden=true')
            assert not summarize([{'path':'/shifts/index','frames':[{'schema':page.evaluate(SCAN)}]}])
            page.set_content('<a data-toggle="tab" href="#dailySearchPanel">Sales - Day</a><div id="dailySearchPanel" hidden></div><a href="#dailySearchPanel" onclick="alert(1)">Other</a>')
            assert tab_control(page,'dailySearchPanel','Sales - Day') is not None
            assert tab_control(page,'dailySearchPanel','Other') is None
            page.locator('a').first.evaluate("e=>e.insertAdjacentHTML('afterend',e.outerHTML)")
            assert tab_control(page,'dailySearchPanel','Sales - Day') is None
            page.set_content('<span>12345@example.test</span><a id="loginUserInfo_location">Example Co</a>')
            ev=page.evaluate(ACCOUNT_EVIDENCE,'12345');assert ev['exact'] and not ev['conflict'] and ev['names']==['Example Co']
            page.locator('body').evaluate("e=>e.insertAdjacentHTML('beforeend','<span>99999@example.test</span>')")
            assert page.evaluate(ACCOUNT_EVIDENCE,'12345')['conflict']
            page.set_content('<table id="real"><thead><tr><th>Date</th><th>Sales</th></tr></thead><tbody><tr><td>11/01/2026</td><td>$123.45</td></tr></tbody></table><table class="DTFC_Cloned"><thead><tr><th>Date</th></tr></thead></table>')
            schema=page.evaluate(SCAN);d=dictionary([{'path':'/shifts/index','account_evidence':'account_verified','frames':[{'schema':schema}]}]);assert len(d)==1 and list(d.values())[0]['store_scope']=='NOT_VERIFIED' and '123.45' not in json.dumps(d)
            print('WIE V4 tab, account and dictionary tests passed.')
        finally:b.close()
    print('Website Intelligence Engine synthetic checks passed.')


def encryption_test():
    k=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    priv=k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption());pub=k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    sample={'private_schema':'synthetic marker'};blob=seal(sample,pub)
    assert 'synthetic marker' not in blob and unseal(blob,priv)==sample
    altered=json.loads(blob);data=bytearray(base64.b64decode(altered['ciphertext']));data[0]^=1;altered['ciphertext']=base64.b64encode(data).decode()
    try:unseal(json.dumps(altered),priv)
    except Exception:pass
    else:raise AssertionError('Tampered catalog accepted')
    print('WIE encryption roundtrip and tamper rejection passed.')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['test','keygen','cloud','decrypt']);ap.add_argument('--public',type=Path);ap.add_argument('--private',type=Path);ap.add_argument('--blob',type=Path);ap.add_argument('--output',type=Path);a=ap.parse_args()
    try:
        if a.mode=='test':selftest();encryption_test()
        elif a.mode=='keygen':keygen(a.private,a.public)
        elif a.mode=='cloud':cloud(a.public,a.output)
        elif a.mode=='decrypt':local_report(a.blob,a.private,a.output)
    except Exception as e:
        print('WIE failed:',type(e).__name__,flush=True);raise SystemExit(1) from None
