"""Archive exact source files locally, by SHA-256, without deleting originals.

The destination is a local operator-managed archive, not a cloud backup.
Run verify after copying it to an independent offline medium.
"""
import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path,PurePosixPath


def digest_file(path):
    sha=hashlib.sha256(); length=0
    with Path(path).open('rb') as stream:
        while chunk:=stream.read(1024*1024): sha.update(chunk);length+=len(chunk)
    return sha.hexdigest(),length


def verify_blob(path,sha,length):
    h=hashlib.sha256(); total=0
    with gzip.open(path,'rb') as source:
        while chunk:=source.read(1024*1024):h.update(chunk);total+=len(chunk)
    if (h.hexdigest(),total)!=(sha,length):raise ValueError('Archive content failed verification')


def archive(dest,roots):
    dest=Path(dest);objects=dest/'objects'
    roots=[Path(p).resolve(strict=True) for p in roots]
    if len({p.name for p in roots})!=len(roots):raise ValueError('Source directory names must be unique')
    if any(dest.resolve()==p or dest.resolve().is_relative_to(p) for p in roots):raise ValueError('Archive may not be inside a source')
    objects.mkdir(parents=True,exist_ok=True)
    entries=[]
    for root in roots:
        if not root.is_dir():raise ValueError('Source must be a directory')
        for path in sorted(root.rglob('*')):
            if path.is_symlink():raise ValueError('Symlinks are not permitted')
            if not path.is_file():continue
            sha,length=digest_file(path);target=objects/(sha+'.gz')
            if not target.exists():
                try:
                    with target.open('xb') as output, path.open('rb') as source:
                        with gzip.GzipFile(filename='',mode='wb',fileobj=output,mtime=0,compresslevel=9) as compressed:
                            while chunk:=source.read(1024*1024):compressed.write(chunk)
                except FileExistsError: pass
            verify_blob(target,sha,length)
            entries.append({'path':root.name+'/'+path.relative_to(root).as_posix(),'sha256':sha,'bytes':length})
    payload=json.dumps({'format':'ec022-cas-v1','entries':entries},sort_keys=True,separators=(',',':')).encode()
    sha=hashlib.sha256(payload).hexdigest(); manifests=dest/'manifests';manifests.mkdir(exist_ok=True)
    target=manifests/(sha+'.json')
    if target.exists() and target.read_bytes()!=payload:raise ValueError('Manifest collision')
    if not target.exists():target.write_bytes(payload)
    return {'manifest':sha,'files':len(entries),'source_bytes':sum(x['bytes'] for x in entries),
            'objects':len({x['sha256'] for x in entries}),
            'object_bytes':sum((objects/(sha+'.gz')).stat().st_size for sha in {x['sha256'] for x in entries})}


def verify(dest,manifest):
    if not re.fullmatch(r'[0-9a-f]{64}',manifest):raise ValueError('Invalid manifest digest')
    dest=Path(dest);raw=(dest/'manifests'/(manifest+'.json')).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest:raise ValueError('Manifest digest mismatch')
    data=json.loads(raw)
    if data['format']!='ec022-cas-v1':raise ValueError('Unexpected manifest format')
    for entry in data['entries']:
        if not re.fullmatch(r'[0-9a-f]{64}',entry['sha256']) or not isinstance(entry['bytes'],int) or entry['bytes']<0:
            raise ValueError('Invalid object identifier')
        verify_blob(dest/'objects'/(entry['sha256']+'.gz'),entry['sha256'],entry['bytes'])
    return {'verified_files':len(data['entries']),'manifest':manifest}


def restore(dest,manifest,output):
    # Verify before creating any restored files. The destination must be new.
    verify(dest,manifest)
    dest=Path(dest);output=Path(output)
    if output.resolve().is_relative_to(dest.resolve()) or dest.resolve().is_relative_to(output.resolve()):raise ValueError('Restore and archive must be separate')
    if output.exists():raise ValueError('Restore destination already exists')
    data=json.loads((dest/'manifests'/(manifest+'.json')).read_bytes())
    checked=[];seen=set()
    for item in data['entries']:
        name=item['path'];parts=PurePosixPath(name).parts
        if not parts or any(part in ('.','..') or ':' in part or '\\' in part for part in parts) or name.startswith('/'):
            raise ValueError('Unsafe archived path')
        key='/'.join(parts)
        if key.casefold() in seen:raise ValueError('Duplicate archived path')
        seen.add(key.casefold());checked.append((item,parts))
    output.mkdir(parents=True,exist_ok=False)
    for item,parts in checked:
        target=output.joinpath(*parts);target.parent.mkdir(parents=True,exist_ok=True)
        with gzip.open(dest/'objects'/(item['sha256']+'.gz'),'rb') as source, target.open('xb') as result:
            while chunk:=source.read(1024*1024):result.write(chunk)
        if digest_file(target)!=(item['sha256'],item['bytes']):raise ValueError('Restored file verification failed')
    return {'restored_files':len(checked),'manifest':manifest}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('archive');a.add_argument('destination',type=Path);a.add_argument('sources',nargs='+',type=Path)
    v=sub.add_parser('verify');v.add_argument('destination',type=Path);v.add_argument('manifest')
    r=sub.add_parser('restore');r.add_argument('destination',type=Path);r.add_argument('manifest');r.add_argument('output',type=Path)
    args=p.parse_args()
    if args.cmd=='archive':result=archive(args.destination,args.sources)
    elif args.cmd=='verify':result=verify(args.destination,args.manifest)
    else:result=restore(args.destination,args.manifest,args.output)
    print(json.dumps(result))


if __name__=='__main__':main()
