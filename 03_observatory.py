"""
Tutorial JUB — 03: Observatory y Catálogos
===========================================

Un Observatory es el contenedor raíz que agrupa catálogos y productos
de un dominio de análisis. Antes de registrar datos necesitas uno activo.

Este paso:
  1. Crea el Observatory para el dataset de benceno
  2. Sube los 4 catálogos (spatial/temporal/interest/regulatory)
     generados en preparacion_datos en un SOLO POST bulk
  3. Enlaza cada catálogo al Observatory con su nivel STORI (level)
  4. Guarda los IDs en .state.json para los pasos siguientes

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: levels al enlazar catálogos
──────────────────────────────────────────────────────────────────────────────

  level 0 → SPATIAL     (dónde ocurre: país, estado, municipio)
  level 1 → TEMPORAL    (cuándo ocurre: año, mes, fecha)
  level 2 → INTEREST    (qué se mide: sustancia, clasificación)
  level 3 → REFERENCE   (normas, umbrales o valores de referencia)

El level no cambia el catálogo — solo le dice al Observatory en qué
dimensión STORI vive cada uno.

──────────────────────────────────────────────────────────────────────────────
PATRÓN: create_observatory vs setup_observatory
──────────────────────────────────────────────────────────────────────────────

  create_observatory()  →  activo inmediatamente
  setup_observatory()   →  pendiente; se activa cuando complete_task() ok

Usa setup_observatory() para flujos con aprobación controlada.
Este tutorial usa create_observatory() para simplicidad.

Prerequisito:
    python tutorial-jub/preparacion_datos/02_generar_catalogos.py

Ejecutar:
    python tutorial-jub/03_observatory.py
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

CATALOGS_FILE  = Path("preparacion_datos/catalogs.json")
STATE_FILE     = Path(".state.json")

OBSERVATORY_ID    = "obs_benceno_retc"
OBSERVATORY_TITLE = "Emisiones de Benceno RETC — México 2004-2014"

# Nivel STORI por tipo de catálogo
CATALOG_LEVELS = {
    "SPATIAL"    : 0,
    "TEMPORAL"   : 1,
    "INTEREST"   : 2,
    "REFERENCE"  : 3,
    "OBSERVABLE" : 4,
}


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def is_conflict(err) -> bool:
    # JUB devuelve 403 (no 409) cuando un observatory con ese ID ya existe
    return any(k in str(err) for k in ("409", "403", "already", "duplicate", "exists", "Forbidden"))


# ── Paso 1: Crear Observatory ─────────────────────────────────────────────────

async def create_observatory(client) -> str | None:
    r = await client.create_observatory(
        DTO.ObservatoryCreateDTO(
            observatory_id = OBSERVATORY_ID,
            title          = OBSERVATORY_TITLE,
            description    = (
                "Registro de Emisiones y Transferencia de Contaminantes (RETC). "
                "Reportes anuales de emisiones de benceno por municipio en México, "
                "con clasificaciones IARC y umbrales normativos NOM."
            ),
            public = True,
        )
    )

    if r.is_ok:
        obs = r.unwrap()
        print(f"  ✓  Observatory creado")
        print(f"     observatory_id : {obs.observatory_id}")
        return obs.observatory_id

    if is_conflict(r.unwrap_err()):
        print(f"  ↩  '{OBSERVATORY_ID}' ya existía — continuando")
        return OBSERVATORY_ID

    print(f"  ✗  ERROR: {r.unwrap_err()}")
    return None


# ── Paso 2: Registrar catálogos en bulk ───────────────────────────────────────
#
# create_bulk_catalogs_from_json() acepta directamente la lista de dicts
# del catalogs.json y los crea en un solo POST.
# Devuelve los catálogos con sus catalog_id asignados por JUB.

async def register_catalogs(client, catalogs: list[dict]) -> list[str]:
    print(f"  Enviando {len(catalogs)} catálogo(s) en bulk...")

    r = await client.create_bulk_catalogs_from_json(data=catalogs)

    if r.is_err:
        print(f"  ✗  ERROR: {r.unwrap_err()}")
        return []

    catalog_ids = r.unwrap().catalog_ids
    for cat_dict, cat_id in zip(catalogs, catalog_ids):
        print(f"  ✓  [{cat_dict['catalog_type']:<12}] {cat_dict['name']}")
        print(f"       catalog_id = {cat_id}")

    return catalog_ids


# ── Paso 3: Enlazar catálogos al Observatory ──────────────────────────────────

async def link_catalogs(client, observatory_id: str, catalog_ids: list[str], originals: list[dict]):
    for cat_id, cat_dict in zip(catalog_ids, originals):
        cat_type = cat_dict.get("catalog_type", "INTEREST")
        level    = CATALOG_LEVELS.get(cat_type, 2)

        r = await client.link_catalog_to_observatory(
            observatory_id,
            DTO.LinkCatalogDTO(catalog_id=cat_id, level=level),
        )

        if r.is_ok:
            print(f"  ✓  {cat_dict['name']}  →  level {level} ({cat_type})")
        elif is_conflict(r.unwrap_err()):
            print(f"  ↩  {cat_dict['name']}  ya enlazado")
        else:
            print(f"  ✗  {cat_dict['name']}  ERROR: {r.unwrap_err()}")


# ── Paso 4: Construir índice value → catalog_item_id ─────────────────────────
#
# DataRecordCreateDTO requiere IDs internos de JUB (itm_xxxx) en spatial_id
# e interest_ids, no los 'value' legibles que definimos nosotros.
# Este índice se guarda en .state.json para que el paso 04 pueda hacer
# la traducción antes de ingestar los records.
#
# Los estados y municipios están anidados en item.children de forma recursiva
# dentro del catálogo espacial — hay que aplanar el árbol completo.

def _flatten_items(items):
    for item in items:
        yield item
        yield from _flatten_items(item.children)


async def build_item_index(client, catalog_ids: list[str]) -> dict[str, str]:
    index: dict[str, str] = {}
    for cat_id in catalog_ids:
        r = await client.get_catalog(cat_id)
        if r.is_err:
            print(f"  ✗  ERROR get_catalog({cat_id}): {r.unwrap_err()}")
            continue
        cat = r.unwrap()
        before = len(index)
        for item in _flatten_items(cat.items):
            index[item.value] = item.catalog_item_id
        print(f"  ✓  [{cat.catalog_type:<12}] {cat.name}  →  {len(index) - before} items")
    print(f"  Total: {len(index)} items indexados")
    return index


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if not CATALOGS_FILE.exists():
        print(f"ERROR: {CATALOGS_FILE} no encontrado.")
        print("Ejecuta primero: python tutorial-jub/preparacion_datos/02_generar_catalogos.py")
        return

    with open(CATALOGS_FILE, encoding="utf-8") as f:
        catalogs = json.load(f)

    section("Conectando a JUB")
    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    client = r.unwrap()
    print(f"  user_id = {client.user_id}")

    section("Paso 1 — Crear Observatory")
    observatory_id = await create_observatory(client)
    if observatory_id is None:
        return

    section("Paso 2 — Registrar Catálogos (bulk)")
    created_catalogs = await register_catalogs(client, catalogs)

    section("Paso 3 — Enlazar Catálogos al Observatory")
    if created_catalogs:
        await link_catalogs(client, observatory_id, created_catalogs, catalogs)

    section("Paso 4 — Construir índice de CatalogItems")
    item_index = await build_item_index(client, created_catalogs) if created_catalogs else {}

    section("Resumen")
    print(f"  Observatory : {observatory_id}")
    print(f"  Catálogos   : {len(created_catalogs)} registrados y enlazados")
    print(f"  Item index  : {len(item_index)} entradas")

    # Guardar estado para los pasos siguientes
    state = {
        "observatory_id": observatory_id,
        "catalog_ids": {cat["name"]: cat_id for cat, cat_id in zip(catalogs, created_catalogs)},
        "item_index": item_index,
    }
    STATE_FILE.parent.mkdir(exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)
    print(f"\n  IDs guardados en {STATE_FILE}")
    print(f"  Siguiente: python tutorial-jub/04_datasource_y_records.py")


if __name__ == "__main__":
    asyncio.run(main())
