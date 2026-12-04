"""Validate the frozen selective EC-022 proposal and all provenance offline.

No database connection, credentials, production writes or approvals.
"""
import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from scripts.ec022_archivo_cas import verify as verify_archive
from scripts.ec022_normalizar_candidatos import observation_key

EXPECTED_SELECTION='7a38a9e584905b75eaf56bd77fe45e4ed939f4c94272f5265ddad0c23ab97c1e'
EXPECTED_ARCHIVE='a7c2f7cb6e984f1738f04dd42d1c488b851b82d104a611e73eea987eff5d245f'
COUNTS={'bcra_cer':9069,'bcra_uva':3898,'bcra_hipotecarios_uva_tna_porcentaje':126,'bcra_tasa_hipotecaria':401,
 'indec_cvs_base_2012':5051,'indec_cvs_registrado_base_2016':3987,'indec_cvs_total_base_2016':3621,
 'indec_ipc_nacional_nivel':119,'indec_ipc_nacional_variacion_mensual':118,'indec_salarios_nivel_general_base_2012':169,
 'indec_salarios_total_base_2016':120,'ripte_variacion_mensual_publicada':385}


def validate(selection,archive,provenance):
    raw=Path(selection).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=EXPECTED_SELECTION:raise ValueError('Selection SHA-256 mismatch')
    data=json.loads(raw)
    if data.get('archivo_manifiesto')!=EXPECTED_ARCHIVE or set(data.get('series',[]))!=set(COUNTS):raise ValueError('Selection metadata mismatch')
    verify_archive(archive,EXPECTED_ARCHIVE)
    archive_doc=json.loads((Path(archive)/'manifests'/(EXPECTED_ARCHIVE+'.json')).read_bytes())
    archive_files={x['path']:x['sha256'] for x in archive_doc['entries']}
    manifests={}; result=[];counts={s:0 for s in COUNTS};seen=set()
    for row in data['observaciones']:
        s=row['serie'];p=date.fromisoformat(row['periodo']);v=Decimal(row['valor']);pub=date.fromisoformat(row['fecha_publicacion']) if row['fecha_publicacion'] else None
        key=(s,p,row['huella'])
        if s not in COUNTS or key in seen or observation_key(s,p,v,pub)!=row['huella']:raise ValueError('Selection contains invalid or duplicate revision')
        seen.add(key);counts[s]+=1
        if not row['manifiestos'] or len(set(row['manifiestos']))!=len(row['manifiestos']):raise ValueError('Missing or repeated source reference')
        for digest in row['manifiestos']:
            if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid provenance identifier')
            if digest not in manifests:
                encoded=(Path(provenance)/(digest+'.json.gz')).read_bytes()
                if hashlib.sha256(encoded).hexdigest()!=digest:raise ValueError('Provenance hash mismatch')
                m=json.loads(gzip.decompress(encoded))
                if m['version']!='ec022-procedencia-v1' or m['archivo_manifiesto']!=EXPECTED_ARCHIVE or archive_files.get(m['archivo_ruta'])!=m['fuente_sha256']:raise ValueError('Provenance archive mismatch')
                m['_observations']={(x[0],x[1],x[4]):(x[2],x[3]) for x in m['observaciones']}
                if len(m['_observations'])!=len(m['observaciones']):raise ValueError('Repeated entry in provenance')
                manifests[digest]=m
            m=manifests[digest]
            if m['_observations'].get((s,str(p),row['huella']))!=(row['valor'],row['fecha_publicacion']):raise ValueError('Selection differs from provenance')
            result.append((s,p,row['huella'],v,pub,m['fuente_sha256'],m['fuente_url'],m['recuperado'],EXPECTED_ARCHIVE,m['archivo_ruta'],digest))
    if counts!=COUNTS or len(seen)!=27064:raise ValueError('Selection coverage mismatch')
    return result,counts
