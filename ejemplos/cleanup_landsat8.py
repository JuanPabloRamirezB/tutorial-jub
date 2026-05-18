"""
Cleanup — Orbifaas

Elimina todos los datos creados por paso_04_11_landsat8.py:
  1. Products de los observatorios Orbifaas
  2. Observatorios  obs_Orbifaas_202034_*
  3. Service "Orbifaas Processing Pipeline"
     └─ Workflow → Stages → Patterns → BuildingBlocks (en cascada)

NOTA: Los catálogos (Orbifaas — Lago de Cuitzeo, Orbifaas — Fechas, Orbifaas — Productos derivados)
      NO se eliminan — son compartidos. ENTIDADES_FEDERATIVAS tampoco (preexistente).

Ejecutar:
    python prueba/cleanup_landsat8.py

Variables de entorno:
    JUB_API_URL   — default: http://localhost:5000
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

SERVICE_NAME       = "Orbifaas Processing Pipeline"
OBSERVATORY_PREFIX = "obs_Orbifaas_202034_"

# ── Helpers ───────────────────────────────────────────────────────────────────

def label(action: str) -> str:
    return f"  [DRY] {action}" if DRY_RUN else f"  {action}"


async def paginate_observatories(jub) -> list:
    """Recorre todas las páginas de observatorios y devuelve la lista completa."""
    all_obs, page, limit = [], 0, 50
    while True:
        r = await jub.list_observatories(page_index=page, limit=limit)
        if r.is_err or not r.unwrap():
            break
        batch = r.unwrap()
        all_obs.extend(batch)
        if len(batch) < limit:
            break
        page += 1
    return all_obs


# ── Paso 1 — Recolectar y eliminar products ───────────────────────────────────

async def delete_products(jub, obs_list: list) -> int:
    """Recoge los product_ids de todos los observatorios Orbifaas y los elimina."""
    product_ids: set[str] = set()

    for obs in obs_list:
        r = await jub.list_observatory_products(obs.observatory_id)
        if r.is_ok:
            for p in r.unwrap():
                product_ids.add(p.product_id)

    print(f"\n{'─'*60}")
    print(f"  Products  ({len(product_ids)} únicos en observatorios Orbifaas)")
    print(f"{'─'*60}")

    deleted = 0
    for pid in product_ids:
        print(label(f"delete_product  {pid}"))
        if not DRY_RUN:
            r = await jub.delete_product(pid)
            if r.is_ok:
                deleted += 1
            else:
                print(f"  ✗  ERROR: {r.unwrap_err()}")
        else:
            deleted += 1

    return deleted


# ── Paso 2 — Eliminar observatorios ──────────────────────────────────────────

async def delete_observatories(jub, obs_list: list) -> int:
    print(f"\n{'─'*60}")
    print(f"  Observatorios  ({len(obs_list)})")
    print(f"{'─'*60}")

    deleted = 0
    for obs in obs_list:
        print(label(f"delete_observatory  {obs.observatory_id}"))
        if not DRY_RUN:
            r = await jub.delete_observatory(obs.observatory_id)
            if r.is_ok:
                deleted += 1
            else:
                print(f"  ✗  ERROR: {r.unwrap_err()}")
        else:
            deleted += 1

    return deleted


# ── Paso 3 — Eliminar service + workflow + stages + patterns + blocks ──────────

async def delete_service_tree(jub) -> None:
    print(f"\n{'─'*60}")
    print(f"  Service: {SERVICE_NAME}")
    print(f"{'─'*60}")

    # Buscar el service por nombre
    search_r = await jub.search_services(DTO.ServiceQueryDTO(
        query=f"jub.v1.SVC(name={SERVICE_NAME})", limit=1
    ))
    if search_r.is_err or not search_r.unwrap():
        print("  ↩  Service no encontrado — nada que eliminar")
        return

    svc = search_r.unwrap()[0]
    print(f"  Encontrado  service_id={svc.service_id}  workflow_id={svc.workflow_id}")

    # Recolectar stage_ids, pattern_ids y building_block_ids antes de borrar
    stage_ids, pattern_ids, block_ids = [], [], []
    if svc.workflow_id:
        wf_r = await jub.get_workflow(svc.workflow_id)
        if wf_r.is_ok:
            stage_ids = wf_r.unwrap().stage_ids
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
    print(label(f"delete_service       {svc.service_id}"))
    if not DRY_RUN:
        r = await jub.delete_service(svc.service_id)
        if r.is_err:
            print(f"  ✗  ERROR: {r.unwrap_err()}")

    if svc.workflow_id:
        print(label(f"delete_workflow      {svc.workflow_id}  (cascade stages={stage_ids})"))
        if not DRY_RUN:
            r = await jub.delete_workflow(svc.workflow_id, cascade=True)
            if r.is_err:
                print(f"  ✗  ERROR: {r.unwrap_err()}")

    for pid in pattern_ids:
        print(label(f"delete_pattern       {pid}"))
        if not DRY_RUN:
            r = await jub.delete_pattern(pid)
            if r.is_err:
                print(f"  ✗  ERROR: {r.unwrap_err()}")

    for bid in block_ids:
        print(label(f"delete_building_block {bid}"))
        if not DRY_RUN:
            r = await jub.delete_building_block(bid)
            if r.is_err:
                print(f"  ✗  ERROR: {r.unwrap_err()}")


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if DRY_RUN:
        print("MODO DRY RUN — no se elimina nada\n")

    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    jub = r.unwrap()
    print(f"Conectado  user_id={jub.user_id}")

    # Filtrar observatorios Orbifaas
    all_obs = await paginate_observatories(jub)
    landsat_obs = [o for o in all_obs if o.observatory_id.startswith(OBSERVATORY_PREFIX)]
    print(f"Observatorios Orbifaas encontrados: {len(landsat_obs)} / {len(all_obs)} totales")

    n_products = await delete_products(jub, landsat_obs)
    n_obs      = await delete_observatories(jub, landsat_obs)
    await delete_service_tree(jub)

    print(f"\n{'='*60}")
    print(f"RESUMEN{'  [DRY RUN]' if DRY_RUN else ''}")
    print(f"{'='*60}")
    print(f"  Products eliminados     : {n_products}")
    print(f"  Observatorios eliminados: {n_obs}")
    print(f"  Service + pipeline      : eliminado")
    print(f"\n  ⚠  Catálogos NO eliminados (delete_catalog no disponible en el cliente):")
    print(f"     · Orbifaas — Lago de Cuitzeo")
    print(f"     · Orbifaas — Fechas")
    print(f"     · Orbifaas — Productos derivados")


if __name__ == "__main__":
    asyncio.run(main())
