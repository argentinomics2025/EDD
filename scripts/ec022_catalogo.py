"""Validate the candidate catalog and match manifests without changing a DB."""
import json
from pathlib import Path

FIELDS={'serie','fuente','frecuencia','unidad','moneda','base','definicion','tipo','ambito'}
DEFAULT=Path(__file__).resolve().parent.parent/'docs/ec022/catalogo_candidato.json'

def load_catalog(path=DEFAULT):
    rows=json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(rows,list) or not rows: raise ValueError('Empty catalog')
    seen=set()
    for row in rows:
        if set(row)!=FIELDS or not all(isinstance(row[k],str) and row[k].strip() for k in ('serie','fuente','unidad','definicion')):
            raise ValueError('Invalid catalog row')
        if row['serie'] in seen or row['frecuencia'] not in ('diaria','mensual') or row['tipo'] not in ('nivel','variacion','tasa','flujo','saldo') or row['ambito'] not in ('general','hipotecario_agregado','hipotecario_uva'):
            raise ValueError('Duplicate or invalid catalog identity')
        if any(row[k] is not None and not isinstance(row[k],str) for k in ('moneda','base')):
            raise ValueError('Invalid optional metadata')
        seen.add(row['serie'])
    return rows

def validate_series(rows,manifests):
    names={r['serie'] for r in rows}
    observed={row['series'] for manifest in manifests for row in manifest['observations']}
    missing=observed-names
    if missing: raise ValueError('Missing catalog series: '+', '.join(sorted(missing)))
    return {'catalog_series':len(names),'observed_series':len(observed),'unused_series':sorted(names-observed)}
