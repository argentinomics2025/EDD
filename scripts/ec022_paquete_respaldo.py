"""Create and verify a local portable evidence and database recovery package."""
import argparse
import gzip
import hashlib
import json
import zipfile
from pathlib import Path
from scripts.ec022_archivo_cas import verify


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()


def create(archive,archive_manifest,provenance,backup,migrations,output):
    archive=Path(archive);provenance=Path(provenance);backup=Path(backup);output=Path(output)
    verify(archive,archive_manifest)
    if not backup.is_file() or not backup.stat().st_size:raise ValueError('Missing database backup')
    files=[]
    for root,prefix in ((archive,'fuentes'),(provenance,'procedencia')):
        for path in sorted(root.rglob('*')):
            if path.is_symlink():raise ValueError('Symlink is not allowed')
            if path.is_file():files.append((path,prefix+'/'+path.relative_to(root).as_posix()))
    proofs=list(provenance.glob('*.json.gz'))
    if len(proofs)!=48:raise ValueError('Unexpected compact manifest count')
    for proof in proofs:
        if sha(proof)!=proof.name.removesuffix('.json.gz'):raise ValueError('Invalid provenance hash')
        doc=json.loads(gzip.decompress(proof.read_bytes()))
        if doc.get('version')!='ec022-procedencia-v1' or doc.get('archivo_manifiesto')!=archive_manifest:raise ValueError('Unexpected provenance reference')
    files.append((backup,'base/datos.dump'))
    for path in map(Path,migrations):
        if not path.is_file():raise ValueError('Missing migration')
        files.append((path,'migraciones/'+path.name))
    names=[name for _,name in files]
    if len(names)!=len(set(names)) or output.exists():raise ValueError('Duplicate path or existing package')
    inventory={'formato':'ec022-paquete-v1','archivo_manifiesto':archive_manifest,'archivos':[{'ruta':name,'sha256':sha(path),'bytes':path.stat().st_size} for path,name in files]}
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
        for path,name in files:z.write(path,name)
        z.writestr('SHA256.json',json.dumps(inventory,ensure_ascii=False,sort_keys=True,separators=(',',':')))
    with zipfile.ZipFile(output) as z:
        if z.testzip() is not None:raise ValueError('Package CRC failure')
        for item in inventory['archivos']:
            h=hashlib.sha256();size=0
            with z.open(item['ruta']) as f:
                while chunk:=f.read(1024*1024):h.update(chunk);size+=len(chunk)
            if h.hexdigest()!=item['sha256'] or size!=item['bytes']:raise ValueError('Package hash mismatch')
    package_hash=sha(output);sidecar=output.with_suffix(output.suffix+'.sha256')
    with sidecar.open('x',encoding='ascii') as f:f.write(package_hash+'  '+output.name+'\n')
    return {'package':str(output),'bytes':output.stat().st_size,'sha256':package_hash,'files':len(files),'independent_copy_verified':False}


def main():
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('archive_manifest');p.add_argument('provenance');p.add_argument('backup');p.add_argument('output');p.add_argument('migrations',nargs='+');a=p.parse_args()
    print(json.dumps(create(a.archive,a.archive_manifest,a.provenance,a.backup,a.migrations,a.output)))

if __name__=='__main__':main()
