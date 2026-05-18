"""
Cleanup OsteoCad — Borra todo lo subido por paso_04_9_osteocad_pacientes.py

Elimina:
  1. Todos los observatorios con prefijo  obs_osteocad_patient_
  2. Los items de los 4 catálogos OsteoCad (por nombre)
     (delete_catalog no existe en la API — solo se borran los items)

Ejecutar:
    python prueba/cleanup_osteocad.py
"""

import asyncio
import os

from jub.client.v2 import JubClientBuilder

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

OBS_PREFIX = "obs_osteocad_"

OSTEOCAD_CATALOG_NAMES = {
    "Región Geográfica — OsteoCad",
    "Dimensión Temporal — OsteoCad",
    "Patología — OsteoCad",
    "Pacientes — OsteoCad",
}


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def _flatten_items(items):
    for item in items:
        yield item
        yield from _flatten_items(item.children)


# ── 1. Observatorios ──────────────────────────────────────────────────────────

async def delete_observatories(jub):
    all_obs = []
    page = 0
    page_size = 50
    while True:
        list_r = await jub.list_observatories(page_index=page, limit=page_size)
        if list_r.is_err:
            print(f"  ✗  ERROR listando observatorios (página {page}): {list_r.unwrap_err()}")
            break
        page_obs = list_r.unwrap()
        all_obs.extend(page_obs)
        if len(page_obs) < page_size:
            break
        page += 1

    targets = [o for o in all_obs if o.observatory_id.startswith(OBS_PREFIX)]
    if not targets:
        print("  Sin observatorios que borrar.")
        return

    print(f"  {len(targets)} observatorio(s) encontrado(s)")
    for obs in targets:
        r = await jub.delete_observatory(obs.observatory_id)
        if r.is_ok:
            print(f"  ✓  {obs.observatory_id}")
        else:
            err = str(r.unwrap_err())
            if "404" in err or "not found" in err.lower():
                print(f"  –  {obs.observatory_id} (ya no existe)")
            else:
                print(f"  ✗  ERROR {obs.observatory_id}: {err}")


# ── 2. Items de catálogos OsteoCad ────────────────────────────────────────────

async def delete_catalog_items(jub):
    list_r = await jub.list_catalogs()
    if list_r.is_err:
        print(f"  ✗  ERROR listando catálogos: {list_r.unwrap_err()}")
        return

    targets = [c for c in list_r.unwrap() if c.name in OSTEOCAD_CATALOG_NAMES]
    if not targets:
        print("  Sin catálogos OsteoCad encontrados.")
        return

    print(f"  {len(targets)} catálogo(s) encontrado(s)")
    for cat_summary in targets:
        cat_r = await jub.get_catalog(cat_summary.catalog_id)
        if cat_r.is_err:
            print(f"  ✗  ERROR leyendo {cat_summary.name}: {cat_r.unwrap_err()}")
            continue

        cat = cat_r.unwrap()
        all_items = list(_flatten_items(cat.items))
        print(f"\n  [{cat.catalog_type}] {cat.name}  →  {len(all_items)} item(s)")

        for item in reversed(all_items):
            dr = await jub.delete_catalog_item(item.catalog_item_id)
            if dr.is_ok:
                print(f"    ✓  {item.value}")
            else:
                err = str(dr.unwrap_err())
                if "404" in err or "not found" in err.lower():
                    print(f"    –  {item.value} (ya no existe)")
                else:
                    print(f"    ✗  ERROR {item.catalog_item_id}: {err}")


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    jub = r.unwrap()
    print(f"Conectado  user_id={jub.user_id}")

    section("1 — Borrando Observatorios OsteoCad")
    await delete_observatories(jub)

    section("2 — Borrando Items de Catálogos OsteoCad")
    await delete_catalog_items(jub)

    section("Cleanup finalizado")
    print("  Puedes volver a ejecutar paso_04_9_osteocad_pacientes.py")


if __name__ == "__main__":
    asyncio.run(main())
