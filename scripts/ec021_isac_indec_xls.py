"""EC-021 ISAC: lector del Excel oficial del INDEC (sh_isac_<año>.xls), sin base de datos.

El INDEC publica este archivo el día del informe; datos.gob.ar lo copia días después.
Solo se leen el Cuadro 1 (ISAC desestacionalizado) y el Cuadro 2.1 (insumos, serie original).
"""
import hashlib
import io
import json
from datetime import date
from decimal import Decimal
from urllib.parse import urlparse

from scripts.ec021_isac_inputs_readonly_audit import FIELDS

MESES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre")
ACTIVITY_SERIES = "INDEC Cuadro 1, serie desestacionalizada, nivel general (base 2004=100)"
INPUTS_SERIES = "INDEC Cuadro 2.1, insumos, serie original (base 2004=100)"
# Orden de columnas del Cuadro 2.1 (desde la tercera): igual al de FIELDS.
EXPECTED_HEAD = ("Artículos sanitarios", "Asfalto", "Cales", "Cemento", "Hierro", "Hormigón",
                 "Ladrillos", "Mosaicos", "Pinturas", "Pisos", "Placas", "Yeso", "Resto")
MAX_BYTES = 6 * 1024 * 1024

def url_for(year):
    return f"https://www.indec.gob.ar/ftp/cuadros/economia/sh_isac_{int(year)}.xls"

def fetch_xls(year, *, http):
    url = url_for(year)
    r = http.get(url, headers={"User-Agent": "EconomiaCriolla-ISAC/1.0"}, timeout=40, allow_redirects=True)
    r.raise_for_status()
    p = urlparse(r.url)
    if p.scheme != "https" or p.hostname != "www.indec.gob.ar" or len(r.history) > 2:
        raise ValueError("INDEC source redirected")
    if not r.content or len(r.content) > MAX_BYTES or not r.content.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("INDEC source missing, oversized or not an Excel file")
    return r.content, url

def _dec(value):
    if isinstance(value, bool) or not isinstance(value, float):
        return None
    d = Decimal(repr(value))
    if not d.is_finite() or d <= 0:
        raise ValueError("ISAC data must be positive and finite")
    return d

def _monthly(sheet, first_col, width):
    """{mes: [valores]} leyendo 'año | mes | datos…'; el año aparece solo en enero."""
    year, out = None, {}
    for r in range(sheet.nrows):
        a, b = sheet.cell_value(r, 0), str(sheet.cell_value(r, 1)).strip()
        if isinstance(a, float):
            year = int(a)
        elif str(a).strip()[:4].isdigit():
            year = int(str(a).strip()[:4])
        if year and b in MESES:
            when = date(year, MESES.index(b) + 1, 1)
            if when in out:
                raise ValueError("Duplicate month in INDEC sheet")
            out[when] = sheet.row_values(r)[first_col:first_col + width]
    return out

def parse_xls(content):
    import xlrd
    wb = xlrd.open_workbook(file_contents=content)
    s1, s2 = wb.sheet_by_name("Cuadro 1"), wb.sheet_by_name("Cuadro 2.1")
    head = [str(c).strip() for c in s2.row_values(2)[2:15]]
    if len(head) != 13 or any(not h.startswith(e) for h, e in zip(head, EXPECTED_HEAD)):
        raise ValueError("Unexpected INDEC inputs columns")
    if "desestacionalizada" not in " ".join(str(c) for c in s1.row_values(2)).lower():
        raise ValueError("Unexpected INDEC activity layout")
    act = _monthly(s1, 6, 1)
    ins = _monthly(s2, 2, 13)
    index = {d: v for d, (x,) in act.items() if (v := _dec(x)) is not None}
    inputs = {}
    for d, vals in ins.items():
        parsed = [_dec(x) for x in vals]
        if all(p is not None for p in parsed):
            inputs[d] = dict(zip(FIELDS, parsed))
    if len(index) < 24 or len(inputs) < 24:
        raise ValueError("Missing INDEC history")
    return index, inputs

def canonical_sha(index, inputs, upto):
    """Huella de lo que se carga (hasta el mes objetivo), no del archivo entero: el INDEC
    lo reemplaza cada mes y la huella de un mes ya cargado no debe cambiar."""
    body = {"index": {d.isoformat(): str(v) for d, v in sorted(index.items()) if d <= upto},
            "inputs": {d.isoformat(): {f: str(v) for f, v in sorted(x.items())}
                       for d, x in sorted(inputs.items()) if d <= upto}}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
