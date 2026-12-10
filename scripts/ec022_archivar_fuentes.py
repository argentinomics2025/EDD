"""Archive ten official files and their exact retrieval metadata, read-only.

A new directory is mandatory. Existing reference files are compared by hash;
changed sources are retained as separate editions, never overwritten.
"""
import argparse
import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from scripts.ec022_prepare_archivos import manifest

SOURCES={
 'bcra_uva':('preser_uva.xls','https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/preser_uva.xls'),
 'bcra_rates':('tas2_ser.txt','https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/tas2_ser.txt'),
 'bcra_balances':('din1_ser.txt','https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/din1_ser.txt'),
 'cvs_2026':('sh_cvs_diarios_2026.xls','https://www.indec.gob.ar/ftp/cuadros/sociedad/sh_cvs_diarios_2026.xls'),
 'cvs_2012':('serie_cvs_diarios_2012.xls','https://sitioanterior.indec.gob.ar/ftp/cuadros/sociedad/serie_cvs_diarios_2012.xls'),
 'salarios_actual':('indice_salarios.csv','https://www.indec.gob.ar/ftp/cuadros/sociedad/indice_salarios.csv'),
 'salarios_2012':('serie_is_2012.xls','https://sitioanterior.indec.gob.ar/ftp/cuadros/sociedad/serie_is_2012.xls'),
 'ipc':('serie_ipc_divisiones.csv','https://www.indec.gob.ar/ftp/cuadros/economia/serie_ipc_divisiones.csv'),
 'ripte_csv':('ripte_historico.csv','https://infra.datos.gob.ar/catalog/sspm/dataset/158/distribution/158.1/download/remuneracion-imponible-promedio-trabajadores-estables-ripte-total-pais-pesos-serie-mensual.csv'),
 'ripte_pdf':('ripte_septiembre_2026.pdf','https://www.argentina.gob.ar/sites/default/files/ripte_septiembre_2026-mdch.pdf')}

def download(url):
    headers={'User-Agent':'Mozilla/5.0 EconomiaCriolla/EC022',
             'Referer':'https://www.bcra.gob.ar/consulta-de-series-estadisticas-en-formato-txt/'}
    with urlopen(Request(url,headers=headers),timeout=90) as response:
        final=urlsplit(response.geturl()); expected=urlsplit(url)
        if final.scheme!='https' or final.hostname!=expected.hostname:
            raise ValueError('Unexpected source redirect')
        raw=response.read(100_000_001)
    if not raw or len(raw)>100_000_000: raise ValueError('Invalid source size')
    return raw

def archive(destination,baseline,reader=download):
    destination=Path(destination); baseline=Path(baseline)
    destination.mkdir(parents=True,exist_ok=False)
    summary={}
    for kind,(filename,url) in SOURCES.items():
        original=baseline/filename
        if not original.is_file(): raise ValueError(f'Missing prior source: {filename}')
        raw=reader(url)
        retrieved=datetime.now(timezone.utc).isoformat()
        digest=hashlib.sha256(raw).hexdigest()
        old_digest=hashlib.sha256(original.read_bytes()).hexdigest()
        data=manifest(kind,raw,retrieved)
        if data['source_url']!=url or data['source_sha256']!=digest: raise ValueError('Source identity mismatch')
        (destination/filename).write_bytes(raw)
        (destination/f'{kind}.manifest.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        summary[kind]={'sha256':digest,'prior_sha256':old_digest,'same_as_prior':digest==old_digest,
                       'retrieved_at':retrieved,'count':len(data['observations'])}
    (destination/'summary.json').write_text(json.dumps(summary,ensure_ascii=False),encoding='utf-8')
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('destination',type=Path);p.add_argument('baseline',type=Path);a=p.parse_args()
    print(json.dumps(archive(a.destination,a.baseline),ensure_ascii=False))

if __name__=='__main__':main()
