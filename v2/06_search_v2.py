"""
Tutorial JUB V2 — Consultas y Búsquedas (Search V2)
===================================================

Explora y verifica los recursos indexados empleando los endpoints de búsqueda global y las consultas DSL de la API V2.

Este paso:
  1. Carga los identificadores clave desde el archivo `.state.json` y autentica en la API V2 mediante token Bearer.
  2. Obtiene los listados generales actualizados de observatorios, catálogos, fuentes de datos (DataSources) y productos.
  3. Ejecuta búsquedas avanzadas y consultas de registros de datos crudos filtrados mediante el lenguaje DSL a través de los nuevos endpoints de búsqueda (Search V2).
  4. Muestra la relación de recursos vinculados directamente al observatorio activo.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Motor de Búsqueda y Consultas DSL V2
──────────────────────────────────────────────────────────────────────────────

  • Permite realizar búsquedas estructuradas y filtrados espaciales o temáticos sobre grandes volúmenes de datos mediante expresiones DSL optimizadas, facilitando la recuperación precisa de registros y metadatos.

Prerequisito:
    Haber ejecutado los scripts previos de ingesta, indexación y creación de productos para contar con recursos activos en el sistema.

Ejecutar:
    python tutorial-jub/v2/06_search_v2.py
"""

import json
import os
from pathlib import Path
import requests

# Configuración 
JUB_URL = os.environ.get("JUB_API_URL", "http://localhost:5000")
API_BASE_V2 = f"{JUB_URL}/api/v2"
HEADERS = {"Content-Type": "application/json"}

USERNAME = os.environ.get("JUB_USERNAME", "invitado")
PASSWORD = os.environ.get("JUB_PASSWORD", "invitado")

STATE_FILE = Path(".state.json")


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def obtener_token() -> str:
    """Autentica y obtiene el token Bearer activo."""
    auth_payload = {
        "username": USERNAME,
        "password": PASSWORD,
        "scope": "jub",
        "expiration": "1h",
        "renew_token": False
    }
    res = requests.post(f"{API_BASE_V2}/users/auth", json=auth_payload, headers=HEADERS)
    if res.status_code == 200:
        return res.json().get("access_token")
    raise Exception(f"Error de autenticación: {res.text}")


def main():
    print("CONSULTAS Y SEARCH V2 EN JUB ")

    if not STATE_FILE.exists():
        print(f"[ERROR] {STATE_FILE} no encontrado. Ejecuta los pasos previos primero.")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)

    observatory_id = state.get("observatory_id")
    source_id = state.get("source_id")

    try:
        token = obtener_token()
        headers_auth = {
            **HEADERS,
            "Authorization": f"Bearer {token}"
        }

        # 1. Listados generales 
        section("1 — Listados generales de recursos")

        # Observatories
        res_obs = requests.get(f"{API_BASE_V2}/observatories", headers=headers_auth)
        if res_obs.status_code == 200:
            obs_list = res_obs.json()
            print(f"  Observatories ({len(obs_list)}):")
            for o in (obs_list if isinstance(obs_list, list) else obs_list.get("observatories", [])):
                oid = o.get("observatory_id")
                marker = " ←" if oid == observatory_id else ""
                print(f"    {oid:<35} {o.get('title', o.get('name'))}{marker}")

        # Catalogs
        res_cats = requests.get(f"{API_BASE_V2}/catalogs", headers=headers_auth)
        if res_cats.status_code == 200:
            cats = res_cats.json()
            cat_items = cats if isinstance(cats, list) else cats.get("catalogs", [])
            print(f"\n  Catálogos ({len(cat_items)}):")
            for c in cat_items:
                print(f"    {c.get('catalog_id',''):<35} [{c.get('catalog_type',''):<12}] {c.get('name','')}")

        # DataSources
        res_sources = requests.get(f"{API_BASE_V2}/datasources", headers=headers_auth)
        if res_sources.status_code == 200:
            sources = res_sources.json()
            src_items = sources if isinstance(sources, list) else sources.get("datasources", [])
            print(f"\n  DataSources ({len(src_items)}):")
            for s in src_items:
                sid = s.get("source_id")
                marker = " ←" if sid == source_id else ""
                print(f"    {sid:<35} {s.get('name','')}{marker}")

        # Products
        res_prods = requests.get(f"{API_BASE_V2}/products", headers=headers_auth)
        if res_prods.status_code == 200:
            prods = res_prods.json()
            prod_items = prods if isinstance(prods, list) else prods.get("products", [])
            print(f"\n  Products ({len(prod_items)}):")
            for p in prod_items:
                print(f"    {p.get('product_id',''):<40} {p.get('name','')}")

        # 2. Búsquedas usando Search V2 (`/api/v2/search/...`) 
        section("2 — Búsquedas avanzadas con el motor Search V2")

        if observatory_id:
            # Buscar Observatorios mediante POST /api/v2/search/observatories
            obs_search_payload = {"query": f"VO({observatory_id})", "limit": 5}
            r_obs_s = requests.post(f"{API_BASE_V2}/search/observatories", json=obs_search_payload, headers=headers_auth)
            if r_obs_s.status_code == 200:
                print(f"  [✓] Búsqueda de Observatorios por DSL exitosa.")

            # Buscar Productos mediante POST /api/v2/search (Search products by DSL)
            prod_search_payload = {"query": f"VO({observatory_id})", "limit": 10}
            r_prod_s = requests.post(f"{API_BASE_V2}/search", json=prod_search_payload, headers=headers_auth)
            if r_prod_s.status_code == 200:
                found_prods = r_prod_s.json()
                print(f"  [✓] Productos encontrados en el Observatorio vía /api/v2/search: {len(found_prods) if isinstance(found_prods, list) else 'OK'}")

        # ── 3. Consultas de Records Crudos (`/api/v2/search/records`) ──
        section("3 — Consultas de Registros de Datos por DSL (Search Records)")

        if not source_id:
            print("  source_id no disponible — omitiendo consultas de records")
        else:
            queries = [
                ("Todos los records de Benceno", "jub.v1.VI(BENCENO)"),
                ("Benceno en Aguascalientes (municipio 001)", "jub.v1.VS(MX_01_001).VI(BENCENO)"),
                ("Todo el estado de Jalisco", "jub.v1.VS(MX_14)"),
            ]

            for label, query in queries:
                # Usamos el nuevo endpoint dedicado /api/v2/search/records
                query_payload = {
                    "query": query,
                    "limit": 5,
                    "skip": 0
                }
                r = requests.post(f"{API_BASE_V2}/search/records", json=query_payload, headers=headers_auth)
                
                if r.status_code == 200:
                    results = r.json()
                    print(f"\n  [{label}]")
                    print(f"    query   : {query}")
                    print(f"    total   : {len(results) if isinstance(results, list) else 'OK'} resultado(s)")
                    
                    if isinstance(results, list) and results:
                        for rec in results[:3]:
                            print(f"      - Record ID: {rec.get('record_id', '?')} | Spatial: {rec.get('spatial_id', '?')}")
                else:
                    print(f"\n  [✗] {label}: {r.status_code} - {r.text}")

        #  4. Recursos enlazados al Observatory 
        section("4 — Recursos vinculados al Observatory")

        if observatory_id:
            # Productos del observatorio
            r_op = requests.get(f"{API_BASE_V2}/observatories/{observatory_id}/products", headers=headers_auth)
            if r_op.status_code == 200:
                obs_prods = r_op.json()
                print(f"  Products enlazados ({len(obs_prods) if isinstance(obs_prods, list) else 'OK'}):")
                for p in (obs_prods if isinstance(obs_prods, list) else []):
                    print(f"    - {p.get('product_id',''):<40} {p.get('name','')}")

            # Catálogos del observatorio
            r_oc = requests.get(f"{API_BASE_V2}/observatories/{observatory_id}/catalogs", headers=headers_auth)
            if r_oc.status_code == 200:
                obs_cats = r_oc.json()
                print(f"\n  Catálogos enlazados ({len(obs_cats) if isinstance(obs_cats, list) else 'OK'}):")
                for c in (obs_cats if isinstance(obs_cats, list) else []):
                    print(f"    - [{c.get('catalog_type',''):<12}] {c.get('name','')}")

        section("Fin del tutorial V2")
        print("  Recursos indexados en JUB:")
        print(f"    Observatory : {observatory_id}")
        print(f"    DataSource  : {source_id}")
        print(f"    Products    : {len(state.get('product_ids', {})) + (1 if state.get('entrada_product_id') else 0)}")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()