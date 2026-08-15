"""
Tutorial JUB — 04: DataSource y DataRecords
============================================

Un DataSource describe el origen de los datos (el CSV) y los DataRecords
son las filas individuales mapeadas al modelo STORI de JUB.

Este paso:
  1. Registra el DataSource (descriptor del CSV — no sube el archivo)
  2. Hace bulk-ingest de los 1048 DataRecords desde data_records.json
     en un SOLO POST usando ingest_records_from_json()
  3. Muestra cómo consultar los records usando el DSL de JUB

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: DataSource vs DataRecord
──────────────────────────────────────────────────────────────────────────────

  DataSource  →  el archivo / base de datos en sí
                 (nombre, formato, URI de conexión)

  DataRecord  →  una fila de ese archivo, mapeada a STORI:
                   spatial_id             → dónde ocurrió
                   temporal_id            → cuándo ocurrió
                   interest_ids           → qué categorías aplican
                   numerical_interest_ids → mediciones numéricas
                   raw_payload            → fila original completa

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: DSL de consulta de JUB
──────────────────────────────────────────────────────────────────────────────

  VS(valor)  →  filtro SPATIAL   (por catalog item value o ID)
  VT(valor)  →  filtro TEMPORAL
  VI(valor)  →  filtro INTEREST
  VO(valor)  →  filtro OBSERVATORY

  Se pueden encadenar:
    VS(MX_01).VT(Y2004).VI(BENCENO)
    → records de Aguascalientes, año 2004, sustancia Benceno

Prerequisito:
    python tutorial-jub/03_observatory.py

Ejecutar:
    python tutorial-jub/04_datasource_y_records.py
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

DATA_RECORDS_FILE = Path("./preparacion_datos/data_records.json")
STATE_FILE        = Path(".state.json")

DATASOURCE = {
    "name"          : "Benceno RETC 2004-2014",
    "description"   : "Emisiones de benceno reportadas al RETC, México, 2004-2014.",
    "format"        : "csv",
    "connection_uri": "file://tutorial-jub/preparacion_datos/emisiones_benceno.csv",
}


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def is_conflict(err) -> bool:
    return any(k in str(err) for k in ("409", "already", "duplicate", "exists"))


# ── Paso 1: Registrar DataSource ──────────────────────────────────────────────
#
# El DataSource es solo un descriptor — dónde vive el archivo, qué formato
# tiene y qué contiene. No sube el archivo en sí.
# Devuelve el source_id asignado por JUB.

async def register_datasource(client) -> str | None:
    r = await client.register_data_source(
        DTO.DataSourceCreateDTO(
            name           = DATASOURCE["name"],
            description    = DATASOURCE["description"],
            format         = DATASOURCE["format"],
            connection_uri = DATASOURCE["connection_uri"],
        )
    )

    if r.is_ok:
        src = r.unwrap()
        print(f"  ✓  DataSource creado")
        print(f"     source_id      = {src.source_id}")
        print(f"     name           = {src.name}")
        print(f"     connection_uri = {DATASOURCE['connection_uri']}")
        return src.source_id

    err = r.unwrap_err()
    if is_conflict(err):
        print(f"  ↩  DataSource ya existía — buscando source_id...")
        list_r = await client.list_data_sources()
        if list_r.is_ok:
            for ds in list_r.unwrap():
                if ds.name == DATASOURCE["name"]:
                    print(f"     source_id = {ds.source_id}")
                    return ds.source_id

    print(f"  ✗  ERROR: {err}")
    return None


# ── Paso 2: Bulk ingest de DataRecords ────────────────────────────────────────
#
# ingest_records_from_json() toma directamente el contenido del JSON
# (la lista de records) y los envía todos en un solo POST.
# Es mucho más eficiente que insertar uno por uno.
#
# IMPORTANTE: DataRecordCreateDTO requiere IDs internos de JUB (itm_xxxx)
# en spatial_id e interest_ids — no los 'values' legibles del catálogo.
# Usamos item_index (value → catalog_item_id) generado en el paso 03.
# Los flags sin catálogo (EXCEDE_NOM_EYT) se mantienen como strings.

async def ingest_records(
    client, source_id: str, records: list[dict], item_index: dict[str, str]
) -> bool:
    for rec in records:
        rec["source_id"] = source_id
        # Resolver spatial_id: value → catalog_item_id
        rec["spatial_id"] = item_index.get(rec["spatial_id"], rec["spatial_id"])
        # Resolver interest_ids: reemplazar values con IDs; mantener flags sin catálogo
        rec["interest_ids"] = [
            item_index.get(iid, iid) for iid in rec.get("interest_ids", [])
        ]

    print(f"  Enviando {len(records)} records en bulk...")

    r = await client.ingest_records_from_json(source_id, data=records)

    if r.is_ok:
        result = r.unwrap()
        print(f"  ✓  Ingest completado")
        print(f"     Records procesados : {getattr(result, 'count', len(records))}")
        return True

    print(f"  ✗  ERROR: {r.unwrap_err()}")
    return False


# ── Paso 3: Consulta con DSL ──────────────────────────────────────────────────
#
# El DSL de JUB permite filtrar records por sus dimensiones STORI.
# Los valores en VS/VT/VI corresponden a los 'value' de los CatalogItems
# (UPPER_SNAKE definidos en 02_generar_catalogos.py).

async def demo_queries(client, source_id: str):
    queries = [
        (
            "Todos los records de Benceno",
            "jub.v1.VI(BENCENO)",
        ),
        (
            "Benceno en Aguascalientes (MX_01_001)",
            "jub.v1.VS(MX_01_001).VI(BENCENO)",
        ),
        (
            "Records del estado de Jalisco (MX_14)",
            "jub.v1.VS(MX_14)",
        ),
        (
            "Que exceden umbral NOM-EYT",
            "jub.v1.VI(EXCEDE_NOM_EYT)",
        ),
    ]

    for label, query in queries:
        r = await client.query_records(
            source_id,
            DTO.DataSourceQueryDTO(query=query, limit=5, skip=0),
        )
        if r.is_ok:
            results = r.unwrap()
            print(f"  ✓  {label}")
            print(f"     query   : {query}")
            print(f"     results : {len(results)} (mostrando hasta 5)")
            for rec in results[:2]:
                r_dict = rec if isinstance(rec, dict) else rec.__dict__
                print(f"       {r_dict.get('record_id','?')}  "
                      f"spatial={r_dict.get('spatial_id','?')}  "
                      f"temporal={r_dict.get('temporal_id','?')}")
        else:
            print(f"  ✗  {label}: {r.unwrap_err()}")
        print()


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    for path in (DATA_RECORDS_FILE, STATE_FILE):
        if not path.exists():
            print(f"ERROR: {path} no encontrado.")
            print("Asegúrate de haber ejecutado los pasos 02 y 03 primero.")
            return

    with open(DATA_RECORDS_FILE, encoding="utf-8") as f:
        records = json.load(f)

    with open(STATE_FILE) as f:
        state = json.load(f)

    section("Conectando a JUB")
    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    client = r.unwrap()
    print(f"  user_id = {client.user_id}")

    section("Paso 1 — Registrar DataSource")
    source_id = await register_datasource(client)
    if source_id is None:
        return

    item_index = state.get("item_index", {})

    section("Paso 2 — Bulk ingest de DataRecords")
    ok = await ingest_records(client, source_id, records, item_index)

    section("Paso 3 — Consultas con DSL")
    if ok:
        await demo_queries(client, source_id)

    # Actualizar state
    state["source_id"] = source_id
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

    section("Resumen")
    print(f"  DataSource : {source_id}")
    print(f"  Records    : {len(records)} ingresados")
    print(f"\n  Siguiente  : python tutorial-jub/05_products.py")


if __name__ == "__main__":
    asyncio.run(main())
