"""Deterministic, content-addressed evidence for every source occurrence."""
import gzip
import hashlib
import io
import json
from pathlib import Path
from scripts.ec022_normalizar_candidatos import decimal_text,observation_key

VERSION='ec022-procedencia-v1'


def encode(batch,archive_manifest,archive_path):
    if not batch:raise ValueError('Empty download')
    first=batch[0];raw_sha,url,retrieved=first[2],first[4],first[5]
    observations=[];seen=set()
    for serie,period,digest,value,source_url,at,published in batch:
        if (digest,source_url,at)!=(raw_sha,url,retrieved):raise ValueError('Mixed downloads')
        if (serie,period) in seen:raise ValueError('Duplicate source observation')
        seen.add((serie,period))
        observations.append([serie,period.isoformat(),decimal_text(value),published.isoformat() if published else None,observation_key(serie,period,value,published)])
    observations.sort(key=lambda x:(x[0],x[1]))
    obj={'version':VERSION,'fuente_sha256':raw_sha,'fuente_url':url,'recuperado':retrieved.isoformat(),
         'archivo_manifiesto':archive_manifest,'archivo_ruta':archive_path,'observaciones':observations}
    payload=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')
    buffer=io.BytesIO()
    with gzip.GzipFile(filename='',mode='wb',fileobj=buffer,compresslevel=9,mtime=0) as stream:stream.write(payload)
    compressed=buffer.getvalue()
    return hashlib.sha256(compressed).hexdigest(),compressed


def build(directory,batches,files,archive_manifest):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);result=[]
    for batch in batches:
        raw_sha=batch[0][2]
        if raw_sha not in files:raise ValueError('Source bytes are not archived')
        sha,blob=encode(batch,archive_manifest,files[raw_sha]);target=directory/(sha+'.json.gz')
        if target.exists():
            if target.read_bytes()!=blob:raise ValueError('Manifest collision')
        else:
            with target.open('xb') as stream:stream.write(blob)
        result.append((sha,target))
    return result


def verify_batch(path,batch,archive_manifest,archive_path):
    sha,expected=encode(batch,archive_manifest,archive_path);actual=Path(path).read_bytes()
    if actual!=expected or Path(path).name!=sha+'.json.gz':raise ValueError('Manifest does not match source observations')
    decoded=json.loads(gzip.decompress(actual))
    if len(decoded['observaciones'])!=len(batch):raise ValueError('Incomplete manifest')
    return sha
