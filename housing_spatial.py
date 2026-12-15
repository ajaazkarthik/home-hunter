"""Match exact address points against the project's dated official source archives."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

from free_spatial_sources import CACHE, school_matches, crime_matches


def run(points):
    result={p['address']:[] for p in points}
    for name,field,matcher in [('catchments','school_catchment',school_matches),('hotspots','crime_hotspots',crime_matches)]:
        path=CACHE/(name+'.zip')
        meta=json.loads((CACHE/(name+'_receipt.json')).read_text())
        with path.open('rb') as archive_file:
            digest=hashlib.file_digest(archive_file,'sha256').hexdigest()
        if digest!=meta['sha256']:
            raise ValueError('Cached spatial archive digest mismatch')
        with zipfile.ZipFile(path) as archive:
            matches=matcher(archive,points)
        for p,match in zip(points,matches,strict=True):
            result[p['address']].append(dict(check=field,summary=match,source=meta['source'],
                         date=meta['retrieved_at'][:10],severity='evidence'))
    return result


if __name__=='__main__':
    print(json.dumps(run(json.load(sys.stdin)),default=str))
