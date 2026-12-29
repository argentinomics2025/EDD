"""EC-100 | Avisa si el Boletín Oficial (primera sección) publicó algo que pueda cambiar las retenciones.

Solo lee la lista pública del día y no escribe en ninguna base. Los títulos son genéricos ("Decreto Nº 524/2025.
Modificación"), así que se marca lo que menciona exportaciones, derechos de exportación, retenciones o el Decreto 423/2026
(el que fija el cronograma vigente de soja, maíz, sorgo y girasol). Habrá falsos positivos: solo abren una issue para revisar.
"""
from __future__ import annotations
import html
import json
import re
import sys
from urllib.request import Request, urlopen

URL = "https://www.boletinoficial.gob.ar/seccion/primera"
BASE = "https://www.boletinoficial.gob.ar"
PATTERN = re.compile(r"exportaci|retenci|decreto\s*(n[º°o.]*\s*)?423\s*/\s*2026", re.I)
LINK = re.compile(r'<a[^>]+href="(/detalleAviso/primera/(\d+)/(\d{8}))"[^>]*>(.*?)</a>', re.S)
MAX_BYTES = 3_000_000


def clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(fragment))).strip()


def matches(page: str) -> list[dict]:
    seen, out = set(), []
    for href, aviso, day, inner in LINK.findall(page):
        title = clean(inner)
        if not title or aviso in seen or not PATTERN.search(title):
            continue
        seen.add(aviso)
        out.append({"id": aviso, "fecha": f"{day[:4]}-{day[4:6]}-{day[6:]}", "titulo": title[:300], "url": BASE + href})
    return out


def main() -> int:
    req = Request(URL, headers={"User-Agent": "EconomiaCriolla-retenciones/1.0"})
    with urlopen(req, timeout=40) as res:
        page = res.read(MAX_BYTES + 1)
    if len(page) > MAX_BYTES:
        print(json.dumps({"error": "respuesta demasiado grande"}))
        return 1
    text = page.decode("utf-8", errors="ignore")
    if not LINK.search(text):
        # Sin ningún aviso la página cambió de formato o no hay edición: se avisa, no se da por bueno.
        print(json.dumps({"error": "no se encontró ningún aviso: ¿cambió el formato?"}))
        return 1
    print(json.dumps({"matches": matches(text)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
