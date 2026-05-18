"""
Cleanup — Flujo de diabetes (xelhua_diabetes_jub.py)

Elimina todos los datos indexados por xelhua_diabetes_jub.py:
  1. Products del observatory obs_xelhua_diabetes
  2. Observatory obs_xelhua_diabetes
  3. Service xel-sol-* + Workflow → Stages → Patterns → BuildingBlocks (cascada)
  4. DataSource xel-ds-examples-dataset2 (+ DataRecords en cascada)
  5. Catálogo "Dataset2 — Variables" (INTEREST)

NO elimina:
  - El catálogo "Entidades Federativas" (SPATIAL preexistente, no creado por el flujo)

Ejecutar:
    python prueba/cleanup_diabetes_jub.py

Variables de entorno:
    JUB_API_URL   — default: https://apix.tamps.cinvestav.mx/jub
    JUB_USERNAME  — default: invitado
    JUB_PASSWORD  — default: invitado
    DRY_RUN       — default: false  (si "true", solo imprime sin borrar)
"""

import asyncio
import os

from jub.client.v2 import JubClientBuilder
import jub.dto.v2 as DTO

# ── Configuración ─────────────────────────────────────────────────────────────

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")
DRY_RUN  = os.environ.get("DRY_RUN", "false").lower() == "true"

OBSERVATORY_ID        = "obs_xelhua_diabetes"
SERVICE_PREFIX        = "xel-sol-"
DATASOURCE_PREFIX     = "xel-ds-"
INTEREST_CATALOG_NAME = "Dataset2 — Variables"

# ── Helpers ───────────────────────────────────────────────────────────────────

def label(action: str) -> str:
    return f"  [DRY] {action}" if DRY_RUN else f"  {action}"

def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")

async def do(jub, coro, dry_label: str):
    """Ejecuta una corutina solo si no es DRY_RUN; imprime el label siempre."""
    print(label(dry_label))
    if DRY_RUN:
        return None
    r = await coro
    if r.is_err:
        print(f"    ✗  ERROR: {r.unwrap_err()}")
    return r


# ── 1. Products ───────────────────────────────────────────────────────────────

async def delete_products(jub) -> int:
    r = await jub.list_observatory_products(OBSERVATORY_ID)
    if r.is_err:
        print(f"  ⚠  No se pudo listar products: {r.unwrap_err()}")
        return 0

    products = r.unwrap()
    print(f"  Products encontrados: {len(products)}")

    deleted = 0
    for p in products:
        r = await do(jub, jub.delete_product(p.product_id),
                     f"delete_product  {p.product_id}  ({p.name})")
        if not DRY_RUN and r and r.is_ok:
            deleted += 1
        elif DRY_RUN:
            deleted += 1

    return deleted


# ── 2. Observatory ────────────────────────────────────────────────────────────

async def delete_observatory(jub) -> bool:
    r = await do(jub, jub.delete_observatory(OBSERVATORY_ID),
                 f"delete_observatory  {OBSERVATORY_ID}")
    return DRY_RUN or (r is not None and r.is_ok)


# ── 3. Service + Workflow + Stages + Patterns + BuildingBlocks ────────────────

async def delete_service_tree(jub) -> int:
    # Buscar todos los services con el prefijo
    list_r = await jub.list_services(limit=200)
    if list_r.is_err:
        print(f"  ⚠  No se pudo listar services: {list_r.unwrap_err()}")
        return 0

    targets = [s for s in list_r.unwrap() if s.name.startswith(SERVICE_PREFIX)]
    print(f"  Services encontrados: {len(targets)}")

    deleted = 0
    for svc in targets:
        print(f"\n  Service: {svc.name}  ({svc.service_id})")

        # Recolectar workflow → stages → patterns → blocks antes de borrar
        wf_id      = svc.workflow_id
        stage_ids  = []
        pattern_ids = []
        block_ids  = []

        if wf_id:
            wf_r = await jub.get_workflow(wf_id)
            if wf_r.is_ok:
                stage_ids = wf_r.unwrap().stage_ids or []
                for sid in stage_ids:
                    st_r = await jub.get_stage(sid)
                    if st_r.is_ok:
                        st = st_r.unwrap()
                        if st.transformation_id:
                            pattern_ids.append(st.transformation_id)
                            pat_r = await jub.get_pattern(st.transformation_id)
                            if pat_r.is_ok and pat_r.unwrap().building_block_id:
                                block_ids.append(pat_r.unwrap().building_block_id)

        # Borrar en orden: service → workflow (cascade stages) → patterns → blocks
        await do(jub, jub.delete_service(svc.service_id),
                 f"delete_service        {svc.service_id}")

        if wf_id:
            await do(jub, jub.delete_workflow(wf_id, cascade=True),
                     f"delete_workflow       {wf_id}  (cascade stages={stage_ids})")

        for pid in pattern_ids:
            await do(jub, jub.delete_pattern(pid),
                     f"delete_pattern        {pid}")

        for bid in block_ids:
            await do(jub, jub.delete_building_block(bid),
                     f"delete_building_block {bid}")

        deleted += 1

    return deleted


# ── 4. DataSources (+ DataRecords en cascada) ─────────────────────────────────

async def delete_datasources(jub) -> int:
    list_r = await jub.list_data_sources()
    if list_r.is_err:
        print(f"  ⚠  No se pudo listar datasources: {list_r.unwrap_err()}")
        return 0

    targets = [d for d in list_r.unwrap() if d.name.startswith(DATASOURCE_PREFIX)]
    print(f"  DataSources encontrados: {len(targets)}")

    deleted = 0
    for ds in targets:
        r = await do(jub, jub.delete_data_source(ds.source_id),
                     f"delete_data_source  {ds.source_id}  ({ds.name})  (+ DataRecords en cascada)")
        if not DRY_RUN and r and r.is_ok:
            deleted += 1
        elif DRY_RUN:
            deleted += 1

    return deleted


# ── 5. Catálogo INTEREST ──────────────────────────────────────────────────────

async def delete_interest_catalog(jub) -> bool:
    list_r = await jub.list_catalogs()
    if list_r.is_err:
        print(f"  ⚠  No se pudo listar catálogos: {list_r.unwrap_err()}")
        return False

    cat = next((c for c in list_r.unwrap() if c.name == INTEREST_CATALOG_NAME), None)
    if not cat:
        print(f"  ↩  Catálogo '{INTEREST_CATALOG_NAME}' no encontrado")
        return True

    print(f"  catalog_id={cat.catalog_id}")
    r = await do(jub, jub.delete_catalog(cat.catalog_id),
                 f"delete_catalog  {cat.catalog_id}  ('{INTEREST_CATALOG_NAME}')")
    return DRY_RUN or (r is not None and r.is_ok)


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if DRY_RUN:
        print("MODO DRY RUN — no se elimina nada\n")

    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    jub = r.unwrap()
    print(f"Conectado  user_id={jub.user_id}  →  {JUB_URL}")

    section("1 — Products")
    n_products = await delete_products(jub)

    section("2 — Observatory")
    await delete_observatory(jub)

    section("3 — Service + Workflow + Stages + Patterns + BuildingBlocks")
    n_services = await delete_service_tree(jub)

    section("4 — DataSources (+ DataRecords)")
    n_datasources = await delete_datasources(jub)

    section("5 — Catálogo INTEREST")
    await delete_interest_catalog(jub)

    section("Resumen")
    print(f"  Products eliminados    : {n_products}")
    print(f"  Services eliminados    : {n_services}")
    print(f"  DataSources eliminados : {n_datasources}")
    if DRY_RUN:
        print(f"\n  [DRY RUN — no se realizó ningún cambio]")


if __name__ == "__main__":
    asyncio.run(main())
