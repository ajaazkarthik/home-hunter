"""Evidence and follow-up for physical condition, records and disputes."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

INSPECTION = 'https://www.nsw.gov.au/housing-and-construction/buying-and-selling-property/buying-property-nsw/inspecting-a-property/inspection-reports'
STRATA = 'https://www.nsw.gov.au/housing-and-construction/strata/buying-a-strata-property'
ORDERS = 'https://www.nsw.gov.au/departments-and-agencies/building-commission/register-of-building-work-orders'
CHECKS = {
    'moisture': ('Mould, damp and water entry', r'\bmou?ld\b|\bmold\b|water ingress|rising damp|moisture|waterproof|efflorescence|water damage|roof leak|musty|condensation',
                 'Check wet areas, balconies, roof, subfloor and ventilation. Obtain moisture readings, leak history, cause of any damage, repair invoices and independent retest.', INSPECTION),
    'structure': ('Structure and foundations', r'structural|subsidence|settlement crack|footings?|underpinn|brick pier|sagging|concrete cancer|spalling|retaining wall|wall cracks?',
                  'Inspect floors, piers, foundations, retaining walls and roof framing. Seek an engineer’s assessment, access limitations and costed repairs for material findings.', INSPECTION),
    'pests': ('Termites, rot and concealed damage', r'termite|timber pest|wood rot|borer|inaccessible subfloor',
              'Obtain a timber pest inspection, treatment history and access to concealed areas.', INSPECTION),
    'services': ('Safety, services and approvals', r'non.?complian|asbestos|cladding|fire safety|unapproved|electrical fault|pool barrier|pool fence',
                 'Check approvals and occupation records, fire safety, pool compliance, electrical and plumbing condition, hazardous materials and inspection exclusions.', INSPECTION),
    'disputes': ('Disputes, claims and notices', r'\bdispute|litigation|tribunal|\bNCAT\b|legal proceedings|mediation|boundary dispute|insurance claim|water penetration claim',
                 'Check vendor disclosures, boundary, fencing, drainage and access disputes, council notices, insurer claims and solicitor correspondence. For strata, search scheme aliases, minutes, complaints, mediation and proceedings.', STRATA),
    'orders': ('Building orders and rectification', r'rectification|prohibition order|stop.work order|building work order|defect bond',
               'Check exact building and scheme in the NSW orders register and council records. Verify scope, current status and independent completion evidence.', ORDERS),
    'strata': ('Shared defects, funding and insurance', r'special lev(y|ies)|capital works|waterproof|common property defect|insurance excess|unfunded',
               'Establish title. For shared property review minutes, fund balances and plan, levies, insurance exclusions, common-property responsibility and outstanding works.', STRATA),
}


def document_pages(path):
    if path.suffix.lower() == '.pdf':
        tool = Path(__file__).with_name('property_pdf_text.js')
        proc = subprocess.run(['/usr/bin/osascript', '-l', 'JavaScript', str(tool), str(path.resolve())],
                              capture_output=True, text=True, timeout=100, check=True)
        return json.loads(proc.stdout)
    if path.suffix.lower() in ('.txt', '.md'):
        return path.read_text(encoding='utf-8-sig').split('\f')
    raise ValueError('Use a local PDF, TXT or Markdown document')


def scan_document(path, scope, observed):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > 80_000_000:
        raise ValueError('Missing document or document exceeds 80 MB')
    pages = document_pages(path)
    issues = []
    for number, page in enumerate(pages, 1):
        for key, (_, pattern, _, _) in CHECKS.items():
            for line in page.splitlines():
                match = re.search(pattern, line, re.I)
                if match:
                    issues.append(dict(check=key, page=number, excerpt=line[max(0, match.start()-100):match.end()+150].strip()))
                    break
    return dict(document=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), date=observed,
                scope=scope, pages=len(pages), unreadable_pages=[i for i, p in enumerate(pages, 1) if not p.strip()],
                mentions=issues, interpretation='Keyword mentions need human interpretation, including negative findings, exclusions and template text.')
