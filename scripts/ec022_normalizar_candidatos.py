"""Read-only prototype: separate semantic observations from source downloads.

This planner does not mutate the existing database or delete raw source bytes.
It is not a migration or a production writer. Each first occurrence points to
the actual raw response that supported it; every input download is retained in
the separate ledger. Reconstructing later occurrences requires the raw files.
"""
import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path

from scripts.ec022_cargar_laboratorio import load_batches


def decimal_text(value):
    value=Decimal(value)
    if not value.is_finite(): raise ValueError('Non-finite economic observation')
    if not value: return '0'
    text=format(value,'f')
    if '.' in text: text=text.rstrip('0').rstrip('.')
    return text


def observation_key(series,period,value,publication):
    document=[series,period.isoformat(),decimal_text(value),publication.isoformat() if publication else None]
    return hashlib.sha256(json.dumps(document,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()


def plan(batches):
    downloads={}; revisions={}; references={}
    for batch in batches:
        for series,period,source_hash,value,url,retrieved,published in batch:
            download=(source_hash,url,retrieved.isoformat())
            downloads[download]=True
            sem=observation_key(series,period,value,published)
            content=(series,period,decimal_text(value),published)
            if sem in revisions and revisions[sem]!=content:
                raise ValueError('Semantic digest collision')
            if sem not in revisions:
                revisions[sem]=content
                references[sem]=download
    periods={(item[0],item[1]) for item in revisions.values()}
    return {'downloads':downloads,'revisions':revisions,'first_sources':references,'periods':periods}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('file_dir','api_dir','update_file_dir','update_api_dir'):p.add_argument(arg,type=Path)
    args=p.parse_args()
    _,batches,raw=load_batches(args.file_dir,args.api_dir,args.update_file_dir,args.update_api_dir)
    result=plan(batches)
    print(json.dumps({'source_bound_rows':len(raw),'download_records':len(result['downloads']),
                      'economic_periods':len(result['periods']),'semantic_revisions':len(result['revisions']),
                      'extra_semantic_revisions':len(result['revisions'])-len(result['periods']),
                      'first_source_references':len(result['first_sources']),'writes':False}))


if __name__=='__main__':main()
