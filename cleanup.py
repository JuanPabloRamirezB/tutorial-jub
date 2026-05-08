"""
Tutorial JUB — Cleanup
======================

Borra todo lo que el tutorial subió a JUB:
  1. Products (del state + búsqueda por nombre)
  2. DataSources (del state + búsqueda por nombre)
  3. Observatory
  4. Catalog items de los 4 catálogos del tutorial
     (delete_catalog no existe en la API — solo se pueden limpiar los items)

Ejecutar desde tutorial-jub/:
    python tutorial-jub/cleanup.py
"""

import asyncio
import json
import os
from pathlib import Path

from jub.client.v2 import JubClientBuilder

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

STATE_FILE = Path(".state.json")

TUTORIAL_DATASOURCE_NAME = "Benceno RETC 2004-2014"
TUTORIAL_OBSERVATORY_ID  = "obs_benceno_retc"
TUTORIAL_CATALOG_NAMES   = {
    "Dimensión Espacial — México",
    "Dimensión Temporal — Años de Reporte",
    "Sustancias Químicas RETC",
    "Umbrales Normativos NOM-RETC",
}


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


async def delete_products(client, product_ids: list[str]):
    for pid in product_ids:
        r = await client.delete_product(pid)
        if r.is_ok:
            print(f"  ✓  product borrado: {pid}")
        else:
            err = str(r.unwrap_err())
            if "404" in err or "not found" in err.lower():
                print(f"  –  product no encontrado (ya borrado?): {pid}")
            else:
                print(f"  ✗  ERROR borrando {pid}: {err}")


async def delete_datasources(client, source_ids: list[str]):
    for sid in source_ids:
        r = await client.delete_data_source(sid)
        if r.is_ok:
            print(f"  ✓  datasource borrado: {sid}")
        else:
            err = str(r.unwrap_err())
            if "404" in err or "not found" in err.lower():
                print(f"  –  datasource no encontrado (ya borrado?): {sid}")
            else:
                print(f"  ✗  ERROR borrando {sid}: {err}")


async def delete_observatory(client, observatory_id: str):
    r = await client.delete_observatory(observatory_id)
    if r.is_ok:
        print(f"  ✓  observatory borrado: {observatory_id}")
    else:
        err = str(r.unwrap_err())
        if "404" in err or "not found" in err.lower():
            print(f"  –  observatory no encontrado (ya borrado?): {observatory_id}")
        else:
            print(f"  ✗  ERROR borrando {observatory_id}: {err}")


def _flatten_items(items):
    for item in items:
        yield item
        yield from _flatten_items(item.children)


async def delete_catalog_items(client, catalog_ids: list[str]):
    for cat_id in catalog_ids:
        r = await client.get_catalog(cat_id)
        if r.is_err:
            err = str(r.unwrap_err())
            if "404" in err or "not found" in err.lower():
                print(f"  –  catálogo no encontrado: {cat_id}")
            else:
                print(f"  ✗  ERROR leyendo catálogo {cat_id}: {err}")
            continue

        cat = r.unwrap()
        all_items = list(_flatten_items(cat.items))
        print(f"  [{cat.catalog_type}] {cat.name}  →  {len(all_items)} items (incl. children)")
        # Borrar en orden inverso (hojas primero, para no romper relaciones)
        for item in reversed(all_items):
            dr = await client.delete_catalog_item(item.catalog_item_id)
            if dr.is_ok:
                print(f"    ✓  {item.value} ({item.catalog_item_id})")
            else:
                err = str(dr.unwrap_err())
                if "404" in err or "not found" in err.lower():
                    print(f"    –  {item.value} ya no existe")
                else:
                    print(f"    ✗  ERROR {item.catalog_item_id}: {err}")


async def main():
    state: dict = {}
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            state = json.load(f)
    else:
        print(f"Nota: {STATE_FILE} no encontrado — usando solo valores predefinidos.")

    section("Conectando a JUB")
    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    client = r.unwrap()
    print(f"  user_id = {client.user_id}")

    # ── 1. Products ────────────────────────────────────────────────
    section("1 — Borrando Products")

    product_ids: set[str] = set()
    for pid in state.get("product_ids", {}).values():
        product_ids.add(pid)
    if state.get("entrada_product_id"):
        product_ids.add(state["entrada_product_id"])

    # Buscar products adicionales en el observatory (por si hay runs previos)
    obs_r = await client.list_observatory_products(TUTORIAL_OBSERVATORY_ID)
    if obs_r.is_ok:
        for p in obs_r.unwrap():
            product_ids.add(p.product_id)

    if product_ids:
        print(f"  {len(product_ids)} products a borrar")
        await delete_products(client, sorted(product_ids))
    else:
        print("  Sin products que borrar")

    # ── 2. DataSources ─────────────────────────────────────────────
    section("2 — Borrando DataSources")

    source_ids: set[str] = set()
    if state.get("source_id"):
        source_ids.add(state["source_id"])

    # Buscar datasources adicionales por nombre (runs previos)
    list_r = await client.list_data_sources()
    if list_r.is_ok:
        for ds in list_r.unwrap():
            if ds.name == TUTORIAL_DATASOURCE_NAME:
                source_ids.add(ds.source_id)

    if source_ids:
        print(f"  {len(source_ids)} datasource(s) a borrar")
        await delete_datasources(client, sorted(source_ids))
    else:
        print("  Sin datasources que borrar")

    # ── 3. Observatory ─────────────────────────────────────────────
    section("3 — Borrando Observatory")
    await delete_observatory(client, TUTORIAL_OBSERVATORY_ID)

    # ── 4. Catalog items ───────────────────────────────────────────
    section("4 — Borrando Catalog Items")
    print("  (delete_catalog no existe en la API — solo se borran los items)")

    catalog_ids: list[str] = list(state.get("catalog_ids", {}).values())

    # Buscar catálogos adicionales por nombre (runs previos)
    cats_r = await client.list_catalogs()
    if cats_r.is_ok:
        for c in cats_r.unwrap():
            if c.name in TUTORIAL_CATALOG_NAMES and c.catalog_id not in catalog_ids:
                catalog_ids.append(c.catalog_id)

    if catalog_ids:
        print(f"  {len(catalog_ids)} catálogo(s) a limpiar")
        await delete_catalog_items(client, catalog_ids)
    else:
        print("  Sin catálogos que limpiar")

    # ── Limpiar state ──────────────────────────────────────────────
    section("Limpieza finalizada")
    if STATE_FILE.exists():
        STATE_FILE.unlink()
        print(f"  .state.json eliminado")
    print("  JUB limpio. Puedes volver a ejecutar el tutorial desde el paso 02.")


if __name__ == "__main__":
    asyncio.run(main())
