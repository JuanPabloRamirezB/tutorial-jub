"""
Tutorial JUB V2 — Creación Múltiple de Productos con Tags
=========================================================

Crea el producto de entrada principal y productos individuales segmentados por año (2004 a 2014) enlazados a un observatorio utilizando la API V2.

Este paso:
  1. Carga el identificador del observatorio desde el archivo de estado local `.state.json` y autentica en la API V2.
  2. Envía una petición POST al endpoint `/api/v2/products` para registrar el producto de entrada del dataset completo de benceno.
  3. Recorre un bucle para crear de forma masiva los productos específicos por cada año, asociándolos al observatorio, y actualiza el archivo de estado con los IDs resultantes.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Gestión y Segmentación de Productos
──────────────────────────────────────────────────────────────────────────────

  • Permite agrupar y organizar conjuntos de datos analíticos bajo un contenedor raíz (Observatory), permitiendo tanto vistas consolidadas como divisiones cronológicas detalladas para su posterior consulta y filtrado.

Prerequisito:
    Haber ejecutado los pasos previos de creación del Observatory para contar con el identificador en `.state.json`.

Ejecutar:
    python tutorial-jub/v2/05_crear_productos_v2.py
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
    print(" CREACIÓN MÚLTIPLE DE PRODUCTOS EN JUB V2 ")

    if not STATE_FILE.exists():
        print(f"[ERROR] No se encontró el archivo {STATE_FILE}. Ejecuta los pasos previos.")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)

    observatory_id = state.get("observatory_id")
    if not observatory_id:
        print("[ERROR] No se encontró 'observatory_id' en .state.json.")
        return

    try:
        token = obtener_token()
        headers_auth = {**HEADERS, "Authorization": f"Bearer {token}"}

        #  1. Crear Product de entrada (Dataset Completo) 
        section("Paso 1 — Creando Product de entrada (Dataset completo)")
        
        entrada_payload = {
            "product_id": "prod-benceno-retc-dataset",
            "name": "Dataset Benceno RETC 2004-2014",
            "description": "Dataset completo de emisiones de benceno reportadas al RETC para México, 2004 a 2014.",
            "observatory_id": observatory_id,
            "catalog_item_ids": [] # Puedes mapear IDs de catálogo aquí si los tienes en state
        }

        res = requests.post(f"{API_BASE_V2}/products", json=entrada_payload, headers=headers_auth)
        entrada_id = None
        
        if res.status_code in [200, 201]:
            entrada_id = res.json().get("product_id")
            print(f"  [✓] Producto de entrada creado: {entrada_id}")
        else:
            print(f"  [i] Es posible que ya exista: {res.status_code} - {res.text}")
            entrada_id = entrada_payload["product_id"]

        # 2. Crear Products por año (2004 - 2014) 
        section("Paso 2 — Creando Products individuales por año")
        
        years = list(range(2004, 2015))
        product_ids = {}

        for year in years:
            prod_id = f"prod-benceno-retc-{year}"
            year_payload = {
                "product_id": prod_id,
                "name": f"Benceno RETC — {year}",
                "description": f"Emisiones de benceno reportadas al RETC en México durante {year}.",
                "observatory_id": observatory_id,
                "catalog_item_ids": []
            }

            r = requests.post(f"{API_BASE_V2}/products", json=year_payload, headers=headers_auth)
            if r.status_code in [200, 201]:
                print(f"  [✓] Creado: {prod_id}")
                product_ids[year] = prod_id
            else:
                print(f"  [↩] Ya existía o hubo detalle en {year}: {r.status_code}")
                product_ids[year] = prod_id

        # 3. Resumen y Actualización de Estado 
        section("Resumen")
        print(f"  Observatory       : {observatory_id}")
        print(f"  Product entrada   : {entrada_id}")
        print(f"  Products por año  : {len(product_ids)} gestionados")

        state["product_ids"] = {str(k): v for k, v in product_ids.items()}
        state["entrada_product_id"] = entrada_id

        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
            
        print(f"\n  [✓] Todos los IDs guardados exitosamente en {STATE_FILE}")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()