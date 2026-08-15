"""
Tutorial JUB V2 — Actualización  Productos
===================================================

Actualiza de forma masiva la información de los productos de entrada y de los productos segmentados por año utilizando la API V2.

Este paso:
  1. Carga los identificadores de los productos desde el archivo de estado local `.state.json` y autentica en la API V2.
  2. Envía una petición PUT al endpoint `/api/v2/products/{product_id}` para actualizar el título, descripción y visibilidad del producto de entrada principal.
  3. Recorre el diccionario de productos segmentados por año para actualizar sus metadatos de manera individual mediante peticiones PUT.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Actualización de Productos
──────────────────────────────────────────────────────────────────────────────

  • Permite modificar metadatos y propiedades de productos ya existentes (como nombre, descripción y estado público) sin alterar las referencias o la estructura de los datos vinculados.

Prerequisito:
    Haber ejecutado previamente los scripts de creación de productos para contar con los IDs en el archivo `.state.json`.

Ejecutar:
    python tutorial-jub/v2/05_actualizar_productos_v2.py
"""

import json
import os
from pathlib import Path
import requests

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
    auth_payload = {"username": USERNAME, "password": PASSWORD, "scope": "jub", "expiration": "1h", "renew_token": False}
    res = requests.post(f"{API_BASE_V2}/users/auth", json=auth_payload, headers=HEADERS)
    if res.status_code == 200:
        return res.json().get("access_token")
    raise Exception(f"Error de autenticación: {res.text}")


def main():
    print(" ACTUALIZACIÓN MASIVA DE PRODUCTOS EN JUB V2")

    if not STATE_FILE.exists():
        print(f"[ERROR] No se encontró el archivo {STATE_FILE}.")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)

    entrada_id = state.get("entrada_product_id")
    product_ids = state.get("product_ids", {})

    if not entrada_id and not product_ids:
        print("[ERROR] No se encontraron productos registrados en .state.json.")
        return

    try:
        token = obtener_token()
        headers_auth = {**HEADERS, "Authorization": f"Bearer {token}"}

        #  1. Actualizar Product de entrada 
        if entrada_id:
            section("Actualizando Product de entrada")
            update_payload = {
                "name": "Dataset Benceno RETC 2004-2014 (Actualizado)",
                "description": "Dataset completo de emisiones de benceno actualizado con nuevas métricas y validaciones.",
                "public": True
            }
            res = requests.put(f"{API_BASE_V2}/products/{entrada_id}", json=update_payload, headers=headers_auth)
            if res.status_code in [200, 204]:
                print(f"  [✓] Producto de entrada actualizado: {entrada_id}")
            else:
                print(f"  [✗] Error al actualizar {entrada_id}: {res.status_code} - {res.text}")

        #  2. Actualizar Products por año 
        if product_ids:
            section("Actualizando Products por año")
            for year, prod_id in product_ids.items():
                year_payload = {
                    "name": f"Benceno RETC — {year} (Revisado)",
                    "description": f"Emisiones de benceno reportadas al RETC en México durante {year} — Versión revisada.",
                    "public": True
                }
                res = requests.put(f"{API_BASE_V2}/products/{prod_id}", json=year_payload, headers=headers_auth)
                if res.status_code in [200, 204]:
                    print(f"  [✓] Actualizado: {prod_id}")
                else:
                    print(f"  [✗] Error en {prod_id}: {res.status_code} - {res.text}")

        print(f"\n[ÉXITO] Proceso de actualización masiva finalizado.")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()