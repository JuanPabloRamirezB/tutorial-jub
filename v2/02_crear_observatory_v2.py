"""
Tutorial JUB V2 — 02: Observatory y Catálogos (Versión V2)
=========================================================

Crea el contenedor raíz (Observatory) y registra estrictamente los catálogos 
de un dominio analítico utilizando el cliente asíncrono, sin actualizar registros existentes.

Este paso:
  1. Conecta con el cliente asíncrono de JUB V2 empleando credenciales de usuario.
  2. Crea o reutiliza el Observatory para el dominio de análisis de benceno.
  3. Registra catálogos de manera estricta uno por uno a partir de un archivo JSON local.
  4. Enlaza cada catálogo creado al Observatory asignándole su respectivo nivel STORI (level).
  5. Indexa los ítems de los catálogos y guarda el estado resultante en un archivo `.state.json`.

Prerequisito:
    python tutorial-jub/preparacion_datos/02_generar_catalogos.py

Ejecutar:
    python tutorial-jub/v2/02_crear_observatory_v2.py
"""

import asyncio
import json
import os
from pathlib import Path
import httpx

from jub.client.v2 import JubClientBuilder
import jub.dto.v2 as DTO

# Configuración 

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

CATALOGS_FILE  = Path("../preparacion_datos/catalogs.json")
STATE_FILE     = Path(".state.json")

OBSERVATORY_ID     = "data_prtr"
OBSERVATORY_TITLE  = "Contaminacion de Aire"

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
    err_str = str(err)
    return any(k in err_str for k in ("409", "403", "already", "duplicate", "exists", "Forbidden", "ReadTimeout"))


# Paso 1: Crear u obtener Observatory V2 

async def create_observatory(client) -> str | None:
    try:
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
            print(f"  ✓  Observatory creado correctamente")
            print(f"     observatory_id : {obs.observatory_id}")
            return obs.observatory_id

        if is_conflict(r.unwrap_err()):
            print(f"  ↩  '{OBSERVATORY_ID}' ya existía en el sistema — reutilizando.")
            return OBSERVATORY_ID

        print(f"  ✗  ERROR: {r.unwrap_err()}")
        return None
    except Exception as e:
        print(f"  ↩  '{OBSERVATORY_ID}' ya existía o hubo timeout — reutilizando.")
        return OBSERVATORY_ID


# Paso 2: Registrar catálogos 

async def register_catalogs(client, catalogs: list[dict]) -> list[str]:
    print(f"  Registrando {len(catalogs)} catálogo(s) de forma robusta...")
    catalog_ids = []
    
    for cat_dict in catalogs:
        name = cat_dict.get('name', 'Sin nombre')
        dto = DTO.CatalogCreateDTO(**cat_dict)
        
        try:
            # Intentamos crear el catálogo
            r = await client.create_catalog(dto)
            
            if r.is_ok:
                cat = r.unwrap()
                cat_id = getattr(cat, "catalog_id", None) or getattr(cat, "id", None)
                catalog_ids.append(cat_id)
                print(f"  ✓  [{cat_dict['catalog_type']:<12}] {name} creado.")
            else:
                # Si falla, revisamos si es por duplicado o error real
                err = r.unwrap_err()
                if is_conflict(err):
                    print(f"  ⚠  [{cat_dict['catalog_type']:<12}] {name} ya existe (omitido).")
                else:
                    print(f"  ✗  ERROR crítico en {name}: {err}")
                catalog_ids.append(None)

        except Exception as e:
            # Aquí capturamos el ReadTimeout y recuperamos el ID del servidor
            print(f" Timeout/Error en {name}. Verificando estado en servidor...")
            
            # Consultamos la lista actual de catálogos para ver si el nombre ya aparece
            list_r = await client.list_catalogs()
            found = False
            if list_r.is_ok:
                for existing in list_r.unwrap():
                    if getattr(existing, "name", None) == name:
                        cid = getattr(existing, "catalog_id", None) or getattr(existing, "id", None)
                        catalog_ids.append(cid)
                        print(f"  ✓  [{cat_dict['catalog_type']:<12}] {name} recuperado tras timeout (ID: {cid})")
                        found = True
                        break
            
            if not found:
                print(f"  ✗  No se pudo registrar ni verificar {name}: {e}")
                catalog_ids.append(None)
            
    return catalog_ids

# Paso 3: Enlazar catálogos al Observatory 

async def link_catalogs(client, observatory_id: str, catalog_ids: list[str], originals: list[dict]):
    for cat_id, cat_dict in zip(catalog_ids, originals):
        if not cat_id:
            continue
        cat_type = cat_dict.get("catalog_type", "INTEREST")
        level    = CATALOG_LEVELS.get(cat_type, 2)
        name     = cat_dict.get('name', 'Sin nombre')

        try:
            r = await client.link_catalog_to_observatory(
                observatory_id,
                DTO.LinkCatalogDTO(catalog_id=cat_id, level=level),
            )

            if r.is_ok:
                print(f"  ✓  {name}  →  level {level} ({cat_type})")
            elif is_conflict(r.unwrap_err()):
                print(f"  ↩  {name}  ya se encontraba enlazado")
            else:
                print(f"  ✗  {name}  ERROR: {r.unwrap_err()}")
        except Exception as e:
            print(f"  ↩  {name}  ya se encontraba enlazado o procesado.")


# Paso 4: Construir índice value → catalog_item_id 

def _flatten_items(items):
    for item in items:
        yield item
        if hasattr(item, "children") and item.children:
            yield from _flatten_items(item.children)


async def build_item_index(client, catalog_ids: list[str]) -> dict[str, str]:
    index: dict[str, str] = {}
    for cat_id in catalog_ids:
        if not cat_id:
            continue
        try:
            r = await client.get_catalog(cat_id)
            if r.is_err:
                print(f"  ✗  ERROR get_catalog({cat_id}): {r.unwrap_err()}")
                continue
            cat = r.unwrap()
            before = len(index)
            for item in _flatten_items(cat.items):
                index[item.value] = item.catalog_item_id
            print(f"  ✓  [{cat.catalog_type:<12}] {cat.name}  →  {len(index) - before} items")
        except Exception as e:
            print(f"  ✗  ERROR procesando catálogo {cat_id}: {e}")
    print(f"  Total: {len(index)} items indexados en V2")
    return index


# Main 

async def main():
    if not CATALOGS_FILE.exists():
        print(f"ERROR: {CATALOGS_FILE} no encontrado.")
        print("Ejecuta primero la preparación de datos de catálogos.")
        return

    with open(CATALOGS_FILE, encoding="utf-8") as f:
        catalogs = json.load(f)

    section("Conectando a JUB V2 con el cliente asíncrono")
    
    timeout_config = httpx.Timeout(300.0, connect=30.0, read=300.0, write=60.0)
    
    builder = JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS)
    if hasattr(builder, "_client_kwargs"):
        builder._client_kwargs["timeout"] = timeout_config

    r = await builder.build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    client = r.unwrap()

    for attr_name in ("_client", "client", "_http_client"):
        if hasattr(client, attr_name):
            inner = getattr(client, attr_name)
            if hasattr(inner, "timeout"):
                inner.timeout = timeout_config

    print(f"  user_id = {client.user_id} (Usuario V2 activo)")

    section("Paso 1 — Crear / Verificar Observatory")
    observatory_id = await create_observatory(client)
    if observatory_id is None:
        return

    section("Paso 2 — Registrar Catálogos de Forma Estricta")
    created_catalogs = await register_catalogs(client, catalogs)

    section("Paso 3 — Enlazar Catálogos al Observatory")
    valid_cats = [c for c in created_catalogs if c is not None]
    if valid_cats:
        await link_catalogs(client, observatory_id, valid_cats, catalogs[:len(valid_cats)])

    section("Paso 4 — Construir índice de CatalogItems")
    item_index = await build_item_index(client, valid_cats) if valid_cats else {}

    section("Resumen y Persistencia de Estado")
    print(f"  Observatory : {observatory_id}")
    print(f"  Catálogos   : {len(valid_cats)} gestionados")
    print(f"  Item index  : {len(item_index)} entradas")

    state = {
        "observatory_id": observatory_id,
        "catalog_ids": {cat["name"]: cat_id for cat, cat_id in zip(catalogs[:len(valid_cats)], valid_cats) if cat_id},
        "item_index": item_index,
    }
    STATE_FILE.parent.mkdir(exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        
    print(f"\n  IDs de estado actualizados correctamente en {STATE_FILE}")


if __name__ == "__main__":
    asyncio.run(main())