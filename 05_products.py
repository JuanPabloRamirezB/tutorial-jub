"""
Tutorial JUB — 05: Products
============================

Un Product en JUB representa un dataset concreto — un archivo de resultados,
un conjunto de datos procesados, o cualquier artefacto de datos con identidad
propia dentro de un Observatory.

Lo que diferencia un Product de un DataSource:
  - DataSource  →  el origen crudo (el CSV, la base de datos)
  - Product     →  un resultado o vista del análisis, con tags semánticos
                   que lo ubican en el espacio STORI del Observatory

Los Products se etiquetan con CatalogItems para que sean buscables y
filtrables por sus dimensiones espacial, temporal e de interés.

Este paso:
  1. Consulta los CatalogItems registrados para usarlos como tags
  2. Crea un Product de entrada (el dataset de benceno en sí)
  3. Crea Products de resultado por año (uno por período temporal)
  4. Enlaza todos los Products al Observatory
  5. Sube un archivo al Product de entrada (upload_product)

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: catalog_item_ids en ProductCreateDTO
──────────────────────────────────────────────────────────────────────────────

Al crear un Product puedes pasar catalog_item_ids — lista de IDs de
CatalogItems que actúan como tags. Esto permite:

  - Filtrar products por dimensión: "todos los products de Aguascalientes"
  - Navegar el Observatory por facetas
  - Relacionar products con el modelo STORI del Observatory

Los IDs son los generados por JUB al crear el catálogo (no el 'value').
Este script los recupera con list_catalog_items() y los indexa por 'value'.

Prerequisito:
    python tutorial-jub/03_observatory.py
    python tutorial-jub/04_datasource_y_records.py

Ejecutar:
    python tutorial-jub/05_products.py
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

STATE_FILE    = Path(".state.json")
CSV_FILE      = Path("./preparacion_datos/emisiones_benceno.csv")


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def is_conflict(err) -> bool:
    return any(k in str(err) for k in ("409", "already", "duplicate", "exists"))


# ── Paso 1: Recuperar CatalogItems para usarlos como tags ────────────────────
#
# Los catalog_item_ids que acepta ProductCreateDTO son los IDs internos
# de JUB (no los 'value' que definimos nosotros).
# En lugar de list_catalog_items() (límite global de 500), usamos get_catalog()
# para cada catálogo propio — devuelve todos sus items embebidos.
#
# El catálogo SPATIAL es jerárquico (MX → estados → municipios): hay que
# aplanar el árbol recursivamente para indexar todos los niveles.

def _flatten_items(items):
    for item in items:
        yield item
        yield from _flatten_items(item.children)


async def fetch_item_index(client, catalog_ids: list[str]) -> dict[str, str]:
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
    print(f"  Total: {len(index)} catalog items indexados")
    return index


# ── Paso 2: Crear un Product ──────────────────────────────────────────────────
#
# Patrón general para crear cualquier Product:
#   1. Construir lista de catalog_item_ids según las dimensiones relevantes
#   2. create_product() — lo registra en JUB
#   3. link_product_to_observatory() — lo hace visible en el Observatory

async def create_product(
    client,
    product_id: str,
    name: str,
    description: str,
    observatory_id: str,
    catalog_item_ids: list[str],
) -> str | None:
    r = await client.create_product(
        DTO.ProductCreateDTO(
            product_id       = product_id,
            name             = name,
            description      = description,
            observatory_id   = observatory_id,
            catalog_item_ids = catalog_item_ids,
        )
    )

    if r.is_ok:
        pid = r.unwrap().product_id
        print(f"  ✓  {name}")
        print(f"     product_id = {pid}")
        return pid

    err = r.unwrap_err()
    if is_conflict(err):
        print(f"  ↩  '{name}' ya existía")
        return product_id  # reutilizar el ID que intentamos crear

    print(f"  ✗  ERROR: {err}")
    return None


async def link_to_observatory(client, product_id: str, observatory_id: str, name: str):
    r = await client.link_product_to_observatory(
        observatory_id,
        DTO.LinkProductDTO(product_id=product_id),
    )
    if r.is_ok:
        print(f"     enlazado al Observatory ✓")
    elif is_conflict(r.unwrap_err()):
        print(f"     ya estaba enlazado")
    else:
        print(f"     ERROR enlace: {r.unwrap_err()}")


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if not STATE_FILE.exists():
        print(f"ERROR: {STATE_FILE} no encontrado.")
        print("Ejecuta primero los pasos 03 y 04.")
        return

    with open(STATE_FILE) as f:
        state = json.load(f)

    observatory_id = state.get("observatory_id")
    source_id      = state.get("source_id")

    if not observatory_id:
        print("ERROR: observatory_id no encontrado en .state.json")
        return

    section("Conectando a JUB")
    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    client = r.unwrap()
    print(f"  user_id = {client.user_id}")

    # ── 1. Recuperar CatalogItems ─────────────────────────────────
    section("Paso 1 — Recuperar CatalogItems")
    catalog_ids = list(state.get("catalog_ids", {}).values())
    item_index = await fetch_item_index(client, catalog_ids)

    # Helpers para resolver value → catalog_item_id
    def item_id(value: str) -> str | None:
        iid = item_index.get(value)
        if not iid:
            print(f"  ⚠  CatalogItem '{value}' no encontrado en el índice")
        return iid

    def item_ids(*values: str) -> list[str]:
        return [iid for v in values if (iid := item_id(v))]

    # ── 2. Product de entrada — el dataset completo ────────────────
    section("Paso 2 — Product de entrada (dataset completo)")

    # Tags: dimensión espacial (México), toda la dimensión temporal,
    # todas las sustancias — describe el alcance completo del dataset
    entrada_tags = item_ids("MX", "BENCENO")

    entrada_id = await create_product(
        client,
        product_id       = "prod-benceno-retc-dataset",
        name             = "Dataset Benceno RETC 2004-2014",
        description      = (
            "Dataset completo de emisiones de benceno reportadas al RETC "
            "para todos los estados y municipios de México, 2004 a 2014."
        ),
        observatory_id   = observatory_id,
        catalog_item_ids = entrada_tags,
    )
    if entrada_id:
        await link_to_observatory(client, entrada_id, observatory_id, "Dataset entrada")

        # Subir el CSV al Product si existe localmente
        if CSV_FILE.exists():
            print(f"  Subiendo {CSV_FILE.name}...")
            up_r = await client.upload_product(entrada_id, str(CSV_FILE))
            if up_r.is_ok:
                resp = up_r.unwrap()
                print(f"  ✓  Archivo subido  job_id={resp.job_id}  status={resp.status}")
            else:
                print(f"  ✗  ERROR upload: {up_r.unwrap_err()}")
        else:
            print(f"  ⚠  CSV no encontrado en {CSV_FILE} — omitiendo upload")

    # ── 3. Products por año (uno por período temporal) ─────────────
    section("Paso 3 — Products por año")

    # Ejemplo: crear un Product por cada año de reporte
    # Cada uno se etiqueta con el CatalogItem temporal correspondiente
    years = list(range(2004, 2015))
    product_ids = {}

    for year in years:
        year_tag  = item_ids(f"Y{year}", "BENCENO")
        prod_id   = f"prod-benceno-retc-{year}"

        pid = await create_product(
            client,
            product_id       = prod_id,
            name             = f"Benceno RETC — {year}",
            description      = f"Emisiones de benceno reportadas al RETC en México durante {year}.",
            observatory_id   = observatory_id,
            catalog_item_ids = year_tag,
        )
        if pid:
            await link_to_observatory(client, pid, observatory_id, f"Benceno {year}")
            product_ids[year] = pid

    # ── Resumen ───────────────────────────────────────────────────
    section("Resumen")
    print(f"  Observatory    : {observatory_id}")
    print(f"  Product entrada: {entrada_id or '—'}")
    print(f"  Products/año   : {len(product_ids)} creados")

    # Actualizar state
    state["product_ids"] = {str(k): v for k, v in product_ids.items()}
    state["entrada_product_id"] = entrada_id
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)
    print(f"\n  IDs guardados en {STATE_FILE}")
    print(f"  Siguiente: python tutorial-jub/06_consultas.py")


if __name__ == "__main__":
    asyncio.run(main())
