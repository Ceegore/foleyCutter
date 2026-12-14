"""Collect installed metadata and npm-lock candidates. Never approve licenses or install anything."""
import argparse
import importlib.metadata as md
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from helpers.contracts import sha256_file, strict_json


def python_candidates(distributions):
    rows=[]
    for d in distributions:
        m=d.metadata
        # All distributions in the selected environment: not a resolved closure of a product.
        paths=[]
        for f in d.files or ():
            if re.match(r'(?i)^(license|licence|notice|copying)([._-]|$)',f.name):
                p=Path(d.locate_file(f))
                if p.is_file():paths.append({'path':str(p.resolve()),'sha256':sha256_file(p)})
        rows.append({'name':m.get('Name'),'version':d.version,'license_expression_claim':m.get('License-Expression'),
                     'license_classifiers': [v for v in m.get_all('Classifier',[]) if v.startswith('License ::')],
                     'requires': list(d.requires or []),'license_files':paths,'review_status':'unreviewed'})
    return sorted(rows,key=lambda x:((x['name'] or '').lower(),x['version']))


def npm_candidates(lock):
    if not isinstance(lock,dict) or lock.get('lockfileVersion') not in (2,3) or not isinstance(lock.get('packages'),dict):
        raise ValueError('NPM_LOCK_V2_OR_V3_REQUIRED')
    rows=[]
    for path,entry in sorted(lock['packages'].items()):
        if path=='':continue
        if not isinstance(entry,dict):raise ValueError('NPM_ENTRY_INVALID')
        # Includes optional/platform/dev/link entries; actual installation & distribution require separate reconciliation.
        rows.append({'lock_path':path,'name_claim':entry.get('name') or path.rsplit('node_modules/',1)[-1],
                     'version':entry.get('version'),'resolved':entry.get('resolved'),'integrity':entry.get('integrity'),
                     'license_claim':entry.get('license'),'dev':entry.get('dev',False),'optional':entry.get('optional',False),
                     'link':entry.get('link',False),'review_status':'unreviewed'})
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--npm-lock',type=Path);a=p.parse_args()
    data={'scope':'candidate inventory only; no SPDX assertion or distribution approval','python_executable':sys.executable,
          'python':python_candidates(md.distributions()),'npm':None,'npm_lock_sha256':None,'approved':False,
          'remaining':['actual locked environment and packaged-file reconciliation','native runtime / DLL / BLAS / FFmpeg / Electron notices','license terms and commercial use / distribution obligations','SBOM and human review']}
    if a.npm_lock:
        data['npm']=npm_candidates(strict_json(a.npm_lock.read_bytes(),limit=32*1024**2));data['npm_lock_sha256']=sha256_file(a.npm_lock)
    with a.out.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2);f.write('\n')
    print(json.dumps({'python_candidates':len(data['python']),'npm_candidates':None if data['npm'] is None else len(data['npm']),'approved':False}));return 0


if __name__=='__main__':raise SystemExit(main())
