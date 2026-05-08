"""
Tutorial JUB — 06: Consultas
=============================

Muestra cómo explorar todo lo que se indexó en los pasos anteriores:
listados, búsquedas por ID y consultas usando el DSL de JUB.

──────────────────────────────────────────────────────────────────────────────
DSL de JUB — referencia rápida
──────────────────────────────────────────────────────────────────────────────

El DSL usa prefijos para filtrar por dimensión STORI:

  VS(valor)   →  SPATIAL   — por value del CatalogItem espacial
  VT(valor)   →  TEMPORAL  — por value del CatalogItem temporal
  VI(valor)   →  INTEREST  — por value del CatalogItem de interés
  VO(obs_id)  →  filtra por Observatory

  Se encadenan con punto:
    VS(MX_01_001).VT(Y2008).VI(BENCENO)
    → records de Aguascalientes municipio 001, año 2008, sustancia Benceno

Para servicios (catalog de BBs):
  jub.v1.SVC(name=xel-sol, public=true)

──────────────────────────────────────────────────────────────────────────────
Qué cubre este script
──────────────────────────────────────────────────────────────────────────────

  1. Listar observatories, catálogos, datasources y products
  2. Recuperar un recurso por ID
  3. Consultar records con el DSL (filtros simples y encadenados)
  4. Listar products del Observatory
  5. Listar catálogos enlazados al Observatory

Prerequisito:
    Haber ejecutado los pasos 03, 04 y 05.

Ejecutar:
    python tutorial-jub/06_consultas.py
"""

import asyncio
import json
import os
from pathlib import Path

from jub.client.v2 import JubClientBuilder
import jub.dto.v2 as DTO

# ── Configuración ─────────────────────────────────────────────────────────────

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

STATE_FILE = Path(".state.json")


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def ok(label: str, result):
    """Imprime el resultado de una operación."""
    if result.is_ok:
        return result.unwrap()
    print(f"  ✗  {label}: {result.unwrap_err()}")
    return None


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if not STATE_FILE.exists():
        print(f"ERROR: {STATE_FILE} no encontrado. Ejecuta los pasos 03-05 primero.")
        return

    with open(STATE_FILE) as f:
        state = json.load(f)

    observatory_id = state.get("observatory_id")
    source_id      = state.get("source_id")

    section("Conectando a JUB")
    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    client = r.unwrap()
    print(f"  user_id = {client.user_id}")

    # ── 1. Listados generales ─────────────────────────────────────
    section("1 — Listados generales")

    obs_list = ok("list_observatories", await client.list_observatories(limit=20))
    if obs_list:
        print(f"  Observatories ({len(obs_list)}):")
        for o in obs_list:
            marker = " ←" if o.observatory_id == observatory_id else ""
            print(f"    {o.observatory_id:<35} {o.title}{marker}")

    cats = ok("list_catalogs", await client.list_catalogs())
    if cats:
        print(f"\n  Catálogos ({len(cats)}):")
        for c in cats:
            print(f"    {c.catalog_id:<35} [{c.catalog_type:<12}] {c.name}")

    sources = ok("list_data_sources", await client.list_data_sources())
    if sources:
        print(f"\n  DataSources ({len(sources)}):")
        for s in sources:
            marker = " ←" if s.source_id == source_id else ""
            print(f"    {s.source_id:<35} {s.name}{marker}")

    prods = ok("list_products", await client.list_products(limit=50))
    if prods:
        print(f"\n  Products ({len(prods)}):")
        for p in prods:
            print(f"    {p.product_id:<40} {p.name}")

    # ── 2. Detalle por ID ─────────────────────────────────────────
    section("2 — Detalle por ID")

    if observatory_id:
        obs = ok("get_observatory", await client.get_observatory(observatory_id))
        if obs:
            print(f"  Observatory : {obs.observatory_id}")
            print(f"  Title       : {obs.title}")
            print(f"  Status      : {getattr(obs, 'status', '—')}")

    if source_id:
        src = ok("get_data_source", await client.get_data_source(source_id))
        if src:
            print(f"\n  DataSource  : {src.source_id}")
            print(f"  Name        : {src.name}")
            print(f"  Format      : {src.format}")
            print(f"  URI         : {getattr(src, 'connection_uri', '—')}")

    # ── 3. Consultas DSL sobre DataRecords ────────────────────────
    section("3 — Consultas DSL")

    if not source_id:
        print("  source_id no disponible — omitiendo consultas DSL")
    else:
        queries = [
            ("Todos los records de Benceno",               "jub.v1.VI(BENCENO)"),
            ("Benceno en Aguascalientes (municipio 001)",  "jub.v1.VS(MX_01_001).VI(BENCENO)"),
            ("Todo el estado de Jalisco",                  "jub.v1.VS(MX_14)"),
            ("Que exceden umbral NOM-EYT",                 "jub.v1.VI(EXCEDE_NOM_EYT)"),
        ]

        for label, query in queries:
            r = await client.query_records(
                source_id,
                DTO.DataSourceQueryDTO(query=query, limit=5, skip=0),
            )
            if r.is_ok:
                results = r.unwrap()
                print(f"\n  [{label}]")
                print(f"  query   : {query}")
                print(f"  total   : {len(results)} resultado(s) (mostrando hasta 3)")
                for rec in results[:3]:
                    r_dict = rec if isinstance(rec, dict) else rec.__dict__
                    num = list(r_dict.get("numerical_interest_ids", {}).items())[:2]
                    print(f"    {r_dict.get('record_id', '?')}  "
                          f"spatial={r_dict.get('spatial_id', '?')}  "
                          f"temporal={str(r_dict.get('temporal_id', '?'))[:10]}  "
                          f"num={num}")
            else:
                print(f"\n  ✗  {label}: {r.unwrap_err()}")

    # ── 4. Products del Observatory ────────────────────────────────
    section("4 — Products del Observatory")

    if observatory_id:
        obs_prods = ok("list_observatory_products",
                       await client.list_observatory_products(observatory_id))
        if obs_prods:
            print(f"  {len(obs_prods)} product(s) en '{observatory_id}':")
            for p in obs_prods:
                print(f"    {p.product_id:<40} {p.name}")

    # ── 5. Catálogos del Observatory ───────────────────────────────
    section("5 — Catálogos enlazados al Observatory")

    if observatory_id:
        obs_cats = ok("list_observatory_catalogs",
                      await client.list_observatory_catalogs(observatory_id))
        if obs_cats:
            print(f"  {len(obs_cats)} catálogo(s) enlazado(s):")
            for c in obs_cats:
                print(f"    level={getattr(c, 'level', '?')}  "
                      f"[{getattr(c, 'catalog_type', '?'):<12}]  {c.name}")

    section("Fin del tutorial")
    print("  Recursos indexados en JUB:")
    print(f"    Observatory : {observatory_id}")
    print(f"    DataSource  : {source_id}")
    print(f"    Products    : {len(state.get('product_ids', {})) + (1 if state.get('entrada_product_id') else 0)}")
    print()
    print("  Para explorar más, consulta:")
    print("    examples/v2/cars/  — ejemplos completos de todos los recursos JUB")


if __name__ == "__main__":
    asyncio.run(main())
