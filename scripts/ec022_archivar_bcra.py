"""Archive exact BCRA UVA/CER API responses and source-bound ingest manifests.

Read-only with respect to databases. The destination must be new; raw response
bytes, SHA-256, query URL, and real UTC retrieval timestamp are preserved.
"""
import argparse
import hashlib
import json
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from zoneinfo import ZoneInfo

BASE='https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias'
SERIES={30:'bcra_cer',31:'bcra_uva'}

def download(url):
    with urlopen(Request(url,headers={'User-Agent':'EconomiaCriolla-EC022/1'}),timeout=45) as response:
        raw=response.read(4_000_001)
    timestamp=datetime.now(timezone.utc).isoformat()
    if not raw or len(raw)>4_000_000: raise ValueError('Unexpected API response size')
    return raw,timestamp

def decode(raw):
    payload=json.loads(raw,parse_float=Decimal)
    if payload.get('status') not in (200,'200') or not isinstance(payload.get('results'),list):
        raise ValueError('Unexpected BCRA response')
    return payload

def archive(destination,reader=download,today=None):
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=False)
    today=today or datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date()
    summary={}
    for ident,name in SERIES.items():
        catalog_url=BASE+'?'+urlencode({'IdVariable':ident,'Limit':10})
        raw,at=reader(catalog_url);catalog=decode(raw)
        entries=catalog['results']
        if len(entries)!=1 or entries[0].get('idVariable')!=ident: raise ValueError('Unexpected BCRA catalog identity')
        meta=entries[0]; description=meta.get('descripcion','').casefold()
        if not (('estabilizaci' in description or 'cer' in description.split()) if ident==30 else ('adquisitivo' in description or 'uva' in description)):
            raise ValueError('Unexpected BCRA series description')
        start=date.fromisoformat(meta['primerFechaInformada'])
        end=min(date.fromisoformat(meta['ultFechaInformada']),today)
        if end<start: raise ValueError('Empty BCRA range')
        (destination/f'{name}_catalog.json').write_bytes(raw)
        (destination/f'{name}_catalog_meta.json').write_text(json.dumps({'source_url':catalog_url,'source_sha256':hashlib.sha256(raw).hexdigest(),'retrieved_at':at}),encoding='utf-8')
        expected=(end-start).days+1; seen=set();count=0
        for offset in range(0,expected,1000):
            url=f'{BASE}/{ident}?'+urlencode({'Desde':start.isoformat(),'Hasta':end.isoformat(),'Limit':1000,'Offset':offset})
            raw,at=reader(url); payload=decode(raw); groups=payload['results']
            if len(groups)!=1 or groups[0].get('idVariable')!=ident: raise ValueError('Unexpected historical identity')
            detail=groups[0].get('detalle')
            if not isinstance(detail,list) or not detail or len(detail)>1000: raise ValueError('Invalid page')
            observations=[]
            for row in detail:
                d=date.fromisoformat(row['fecha']); value=Decimal(str(row['valor']))
                if d in seen or not start<=d<=end or not value.is_finite() or value<=0: raise ValueError('Invalid BCRA observation')
                seen.add(d);observations.append({'series':name,'period':d.isoformat(),'value':str(value)})
            digest=hashlib.sha256(raw).hexdigest();stem=f'{name}_{offset:05d}'
            (destination/f'{stem}.json').write_bytes(raw)
            m={'source_url':url,'source_sha256':digest,'retrieved_at':at,'publication_date':None,'observations':observations}
            (destination/f'{stem}.manifest.json').write_text(json.dumps(m,ensure_ascii=False),encoding='utf-8')
            count+=len(observations)
        if count!=expected or len(seen)!=expected: raise ValueError('Incomplete BCRA daily history')
        summary[name]={'count':count,'first':str(start),'last':str(end)}
    (destination/'summary.json').write_text(json.dumps(summary),encoding='utf-8')
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('destination',type=Path);args=p.parse_args()
    print(json.dumps(archive(args.destination)))

if __name__=='__main__':main()
