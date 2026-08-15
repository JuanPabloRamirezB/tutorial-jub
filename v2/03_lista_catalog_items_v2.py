"""
Tutorial JUB V2 — Extracción de Catalog Items
=============================================

Recorre los catálogos enlazados a un observatorio específico y extrae de forma detallada todos sus ítems utilizando la API V2.

Este paso:
  1. Carga el identificador del observatorio desde el archivo de estado local `.state.json` y autentica en la API V2.
  2. Obtiene el listado de catálogos enlazados al observatorio y consulta de forma individual cada uno para extraer sus elementos y jerarquías (hijos).
  3. Realiza una consulta al endpoint general de ítems (`/api/v2/catalog-items`) para verificar el total global registrado en el sistema.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Extracción Jerárquica de Ítems
──────────────────────────────────────────────────────────────────────────────

  • Permite recorrer estructuras anidadas (como taxonomías o clasificaciones) dentro de los catálogos mediante peticiones dirigidas a los endpoints de la API, facilitando la auditoría y validación de los datos.

Prerequisito:
    Haber ejecutado previamente los scripts de creación del Observatory e indexación de catálogos.

Ejecutar:
    python tutorial-jub/v2/03_lista_catalog_items_v2.py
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
    print(" EXRAYENDO CATALOG ITEMS DE JUB V2 ")

    if not STATE_FILE.exists():
        print(f"[ERROR] No se encontró {STATE_FILE}. Ejecuta primero el paso de creación del observatory.")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)

    observatory_id = state.get("observatory_id")

    try:
        token = obtener_token()
        headers_auth = {
            **HEADERS,
            "Authorization": f"Bearer {token}"
        }

        # 1. Obtener los catálogos vinculados al observatorio
        section(f"1. Catálogos enlazados al Observatory: {observatory_id}")
        res = requests.get(f"{API_BASE_V2}/observatories/{observatory_id}/catalogs", headers=headers_auth)
        
        if res.status_code != 200:
            print(f"[ERROR] No se pudieron obtener los catálogos: {res.text}")
            return

        catalogs = res.json()
        print(f"  Total de catálogos vinculados encontrados: {len(catalogs) if isinstance(catalogs, list) else 'Registrados'}")

        # 2. Recorrer cada catálogo para extraer sus items mediante GET /api/v2/catalogs/{catalog_id}
        section("2. Extracción detallada de Catalog Items por Catálogo")
        
        total_items_global = 0

        # Manejar si la respuesta es lista o diccionario estructurado
        catalog_list = catalogs if isinstance(catalogs, list) else catalogs.get("catalogs", [])

        for cat in catalog_list:
            cat_id = cat.get("catalog_id") or cat.get("id")
            cat_name = cat.get("name", "Catálogo sin nombre")
            
            if not cat_id:
                continue

            print(f"\n  Consultando catálogo: [{cat_name}] (ID: {cat_id})")
            
            detail_res = requests.get(f"{API_BASE_V2}/catalogs/{cat_id}", headers=headers_auth)
            if detail_res.status_code == 200:
                cat_data = detail_res.json()
                items = cat_data.get("items", [])
                print(f"    -> Items raíz encontrados: {len(items)}")
                
                def print_items(item_list, indent=4):
                    count = 0
                    for item in item_list:
                        count += 1
                        item_id = item.get("catalog_item_id") or item.get("id")
                        val = item.get("value")
                        print(f"{' ' * indent}- [ID: {item_id}] Valor: {val}")
                        
                        children = item.get("children", [])
                        if children:
                            count += print_items(children, indent + 4)
                    return count

                items_count = print_items(items)
                total_items_global += items_count
            else:
                print(f"    [✗] Error al obtener detalle del catálogo: {detail_res.text}")

        # 3. Listado plano general (vía /api/v2/catalog-items)
        section("3. Listado plano general (vía /api/v2/catalog-items)")
        all_items_res = requests.get(f"{API_BASE_V2}/catalog-items", headers=headers_auth)
        if all_items_res.status_code == 200:
            all_items = all_items_res.json()
            print(f"  Total de catalog-items en la base de datos general: {len(all_items) if isinstance(all_items, list) else 'Registrados'}")
        
        print(f"\n[ÉXITO] Proceso finalizado. Total de items procesados en los catálogos del observatorio: {total_items_global}")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()