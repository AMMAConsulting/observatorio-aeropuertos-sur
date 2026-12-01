# -*- coding: utf-8 -*-
"""UK Civil Aviation Authority - tabla 12.1 (International Air Passenger Traffic
Route Analysis), mensual.

Pasajeros entre cada aeropuerto britanico y cada aeropuerto extranjero, en los dos
sentidos, contados por los aeropuertos del Reino Unido. Sirve para ver el mercado
britanico con mucho menos retraso que Eurostat (el Reino Unido salio de Eurostat
con el Brexit y avia_par_es solo lo recoge desde el lado espanol, con ano y medio
de retraso): la CAA publica cada mes con unos dos meses de desfase.

No es el total de pasajeros del aeropuerto andaluz, solo los de rutas con el Reino
Unido: no se suma con Aena ni con Gibraltar.

Pagina de cada mes:
  https://www.caa.co.uk/data-and-analysis/uk-aviation-market/airports/uk-airport-data/uk-airport-data-AAAA/mes-AAAA/
con un enlace «Table 12 1 Intl Air Pax Traffic Route Analysis (CSV…)».

Cache: pipeline/cache/caa.json guarda {'AAAA-MM': {IATA: pasajeros}}; cada pasada
solo vuelve a pedir los meses que faltan y los tres ultimos (la CAA revisa).
"""

import csv
import datetime
import io
import json
import os
import re
import urllib.parse

from .comun import get, ok, aviso

BASE = ("https://www.caa.co.uk/data-and-analysis/uk-aviation-market/airports/"
        "uk-airport-data/uk-airport-data-{a}/{mes}-{a}/")
MESES = ["january", "february", "march", "april", "may", "june", "july", "august",
         "september", "october", "november", "december"]
DESDE = "2019-01"          # referencia prepandemia
NOMBRES = {"MALAGA": "AGP", "SEVILLE": "SVQ", "SEVILLA": "SVQ", "GRANADA": "GRX",
           "ALMERIA": "LEI", "JEREZ": "XRY", "GIBRALTAR": "GIB",
           "MADRID": "MAD", "BARCELONA": "BCN"}
IATA = ["AGP", "SVQ", "GRX", "LEI", "XRY", "GIB", "MAD", "BCN"]


def _meses(desde, hasta):
    y, m = int(desde[:4]), int(desde[5:])
    while f"{y}-{m:02d}" <= hasta:
        yield f"{y}-{m:02d}"
        m += 1
        if m == 13:
            y, m = y + 1, 1


def _mes(per):
    """{IATA: pasajeros} de un mes, o None si la CAA aun no lo ha publicado."""
    a, m = per[:4], int(per[5:])
    pagina = BASE.format(a=a, mes=MESES[m - 1])
    try:
        html = get(pagina, timeout=60, reintentos=2).decode("utf-8", "replace")
    except Exception:                                             # noqa: BLE001
        return None                                               # 404: mes sin publicar
    enlace = None
    for mm in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        t = " ".join(re.sub(r"<[^>]+>", " ", mm.group(2)).split())
        if re.search(r"12[ .]1\b", t) and "CSV" in t.upper():
            enlace = urllib.parse.urljoin(pagina, mm.group(1))
            break
    if not enlace:
        return None
    try:
        texto = get(enlace, timeout=120).decode("utf-8-sig", "replace").replace("\r\r\n", "\n")
    except Exception:                                             # noqa: BLE001
        return None                                               # se reintenta en la siguiente pasada
    res = {}
    for r in csv.DictReader(io.StringIO(texto)):
        if r.get("foreign_country") not in ("SPAIN", "GIBRALTAR"):
            continue
        cod = NOMBRES.get((r.get("foreign_airport") or "").strip().upper())
        if not cod:
            continue
        if r.get("this_period") != f"{a}{m:02d}":
            raise RuntimeError(f"CAA {per}: el CSV trae el periodo {r.get('this_period')}")
        res[cod] = res.get(cod, 0) + int(float(r.get("total_pax_this_period") or 0))
    return res


def _guardar(ruta, cache):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(cache.items())), f, ensure_ascii=False, separators=(",", ":"))


def recoger(ruta_cache):
    cache = {}
    if os.path.exists(ruta_cache):
        with open(ruta_cache, encoding="utf-8") as f:
            cache = json.load(f)
    hoy = datetime.date.today()
    hasta = f"{hoy.year}-{hoy.month:02d}"
    todos = list(_meses(DESDE, hasta))
    recientes = set(sorted(cache)[-3:])
    nuevos = 0
    for per in todos:
        if per in cache and per not in recientes:
            continue
        d = _mes(per)
        if d is None:
            if per < todos[-6]:
                aviso(f"CAA {per}: no se encuentra la tabla 12.1")
            continue
        cache[per] = d
        nuevos += 1
        if nuevos % 12 == 0:
            _guardar(ruta_cache, cache)                           # un corte no tira lo descargado
    if not cache:
        raise RuntimeError("la CAA no devuelve ningun mes")
    _guardar(ruta_cache, cache)
    x = sorted(cache)
    x = list(_meses(x[0], x[-1]))
    res = {
        "x": x,
        "pax": {c: [cache.get(p, {}).get(c) if p in cache else None for p in x] for c in IATA},
        "url": "https://www.caa.co.uk/data-and-analysis/uk-aviation-market/airports/uk-airport-data/",
    }
    ok(f"CAA: {x[0]} a {x[-1]} ({nuevos} meses descargados)")
    return res
