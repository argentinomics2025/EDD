"""Verify a binary data backup via temporary tables on the local lab connection.

This checks data restoration, not schema/role restoration or off-machine copies.
"""
import gzip
import hashlib
import json
import os
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

TABLES=[('public','ec022_series'),('public','ec022_observaciones'),('public','ec022_aprobaciones'),('ec022_privado','descargas_v2'),('ec022_privado','revisiones_v2'),('ec022_privado','aprobaciones_v2')]


def main():
    dsn=os.environ.get('EC022_TEST_DSN','');parts=conninfo_to_dict(dsn)
    if os.environ.get('EC022_LAB_PROJECT')!='ec022lab08f2e7bbd3db' or parts.get('host') not in ('localhost','127.0.0.1','::1') or parts.get('dbname')!='postgres' or parts.get('user')!='postgres' or not parts.get('port'):raise SystemExit('Unexpected laboratory identity')
    root=Path(os.environ['EC022_BACKUP_DIR']);root.mkdir(parents=True,exist_ok=True)
    dest=root/('ec022_data_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));dest.mkdir(exist_ok=False)
    results=[]
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as q:
            q.execute('set transaction isolation level repeatable read')
            for n,(schema,table) in enumerate(TABLES):
                source=sql.Identifier(schema,table);temp=sql.Identifier('ec022_restore_'+str(n));path=dest/(schema+'__'+table+'.copy.gz')
                q.execute(sql.SQL('create temporary table {} (like {}) on commit drop').format(temp,source))
                with path.open('xb') as raw,gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as output:
                    with q.copy(sql.SQL('copy {} to stdout (format binary)').format(source)) as cp:
                        for block in cp:output.write(block)
                with gzip.open(path,'rb') as inp:
                    with q.copy(sql.SQL('copy {} from stdin (format binary)').format(temp)) as cp:
                        while chunk:=inp.read(1024*1024):cp.write(chunk)
                q.execute(sql.SQL('select not exists ((select * from {} except all select * from {}) union all (select * from {} except all select * from {}))').format(source,temp,temp,source))
                if not q.fetchone()[0]:raise ValueError('Restored data differ: '+table)
                q.execute(sql.SQL('select count(*) from {}').format(temp));count=q.fetchone()[0]
                results.append({'table':schema+'.'+table,'rows':count,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size})
    print(json.dumps({'directory':str(dest),'tables':results,'scope':'data-only temporary-table recovery; schema and off-machine recovery not tested'}))


if __name__=='__main__':main()
