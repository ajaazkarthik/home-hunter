"""Local-only document browser and owner upload. Never serves arbitrary filesystem paths."""
from html import escape as E
import re
from urllib.parse import urlencode
from email.parser import BytesParser
from email import policy
import contract_library as C
MAX=80*1024*1024+65536
def href(i):return '/contract-pdf?'+urlencode({'id':i})
def finding_link(A,x):
 m=re.fullmatch(r'Archive PDF #(\d+)',x.get('document') or '')
 if m:
  i=int(m[1]);d=C.get(i)
  if d and d['property_key']==x['property_key'] and C.path_for(d):
   return ' · '.join('<a href="'+href(i)+'#page='+p+'" target="_blank" rel="noopener">PDF page '+p+'</a>' for p in re.findall(r'\d+',x['pages']))
 return 'PDF page '+E(x['pages'])
def entries(A,docs):
 out=[]
 for d in docs:
  p=C.path_for(d)
  label=E(d['kind']+': '+d['name'])
  link=f'<a href="{href(d["id"])}" target="_blank" rel="noopener">{label}</a>' if p else label
  source=d['source'];src=f' · <a href="{E(source,quote=True)}" target="_blank" rel="noreferrer">Source email</a>' if source.startswith('https://mail.google.com/') else ''
  out.append('<li>'+link+'<br><small>'+E(d['extraction'] or 'Not indexed')+ (f' · {d["pages"]} PDF pages · {d["text_pages"]} with text' if d['pages'] else '')+src+('</small><br><small>Mac storage: '+E(str(p.relative_to(C.ROOT))) if p else '')+'</small></li>')
 return '<ul>'+''.join(out)+'</ul>' if out else '<p>No original PDF archived yet.</p>'
def form(A,token,key='',address=''):
 return '<details><summary>Attach a PDF</summary><form method="post" action="/contract-upload" enctype="multipart/form-data" class="feedbackform"><input type="hidden" name="csrf" value="'+E(token,quote=True)+'"><input type="hidden" name="key" value="'+E(key,quote=True)+'">'+('<input type="hidden" name="address" value="'+E(address,quote=True)+'">' if key else '<label>Exact property address<input name="address" required maxlength="200"></label>')+'<label>Document type<select name="kind">'+''.join('<option>'+E(x)+'</option>' for x in C.KINDS)+'</select></label><label>PDF file (up to 80 MB)<input type="file" name="pdf" accept="application/pdf,.pdf" required></label><button>Save original PDF</button></form></details>'
def panel(A,r,token,forms=True):
 docs=C.rows(r['_key'])
 return '<div class="document-library"><h3>Saved property documents</h3>'+entries(A,docs)+(form(A,token,r['_key'],r['a']) if forms else '')+'<p class="muted">Original documents stay on this Mac. AI receives page-labelled text excerpts and saved findings; scanned pages and legal interpretation need manual review.</p></div>'
def page(A,token):
 docs=C.rows();keys={r['_key'] for r in A.data()[0]};groups={}
 for d in docs:groups.setdefault(d['property_key'],[]).append(d)
 body='<h1>Property document library</h1><p>Original PDFs and page-cited key findings, including properties no longer advertised. Different versions are retained; duplicate PDFs are not copied twice. These are targeted document reviews, not full legal clearance. Unreadable or unreviewed pages and missing strata reports still need checking.</p>'+form(A,token)
 for k,ds in sorted(groups.items(),key=lambda x:x[1][0]['address'].lower()):
  d=ds[0];label=E(d['address']);label='<a href="'+E(A.propurl(k),quote=True)+'#contract">'+label+'</a>' if k in keys else label+' <small>· not in current inventory</small>'
  from evidence import rows
  findings=rows(A,'contract_findings',k)
  review='<h3>Key findings from documents</h3>'+(''.join('<p><strong>'+E(x['topic'])+' · '+E({'hold':'Hold / serious risk','check':'Review / confirm','ok':'No issue in cited scope'}.get(x['level'],x['level']))+'</strong><br>'+E(x['finding'])+'<br><small>'+finding_link(A,x)+'</small></p>' for x in findings) if findings else '<p>No page-cited findings saved yet.</p>')
  body+='<section class="panel" id="document-'+str(d['id'])+'"><h2>'+label+'</h2>'+entries(A,ds)+review+form(A,token,k,d['address'])+'</section>'
 return A.page('Property documents',body)
def upload(A,handler,token):
 n=int(handler.headers.get('Content-Length','0'));typ=handler.headers.get('Content-Type','')
 if n<=0 or n>MAX or not typ.startswith('multipart/form-data;'):raise ValueError('Choose a PDF under 80 MB')
 m=BytesParser(policy=policy.default).parsebytes(('Content-Type: '+typ+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+handler.rfile.read(n))
 fields={};pdf=None;name=None
 for part in m.iter_parts():
  k=part.get_param('name',header='content-disposition');b=part.get_payload(decode=True)
  if k=='pdf':pdf=b;name=part.get_filename() or 'contract.pdf'
  elif k in ('csrf','key','address','kind'):fields[k]=b.decode('utf8')
 import secrets
 if not secrets.compare_digest(fields.get('csrf',''),token):raise ValueError('Invalid form token')
 k=fields.get('key','');address=fields.get('address','').strip()
 if k:
  r=next((x for x in A.data()[0] if x['_key']==k),None)
  if r:address=r['a']
  elif not any(d['address']==address for d in C.rows(k)):raise ValueError('Unknown property')
  if C.address_key(address)!=k:raise ValueError('Address mismatch')
 if not pdf or not address:raise ValueError('Address and PDF required')
 C.ingest(address,fields.get('kind',''),name,pdf,'Owner uploaded PDF')
 return A.propurl(k)+'#contract' if k and any(r['_key']==k for r in A.data()[0]) else '/contracts'
