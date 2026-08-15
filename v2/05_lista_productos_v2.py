"""
Tutorial JUB V2 — Listar Todos los Productos
=============================================

Obtiene y muestra el listado completo de productos registrados en el sistema utilizando la API V2.

Este paso:
  1. Autentica en la API V2 para obtener un token Bearer activo.
  2. Ejecuta una petición GET al endpoint `/api/v2/products` para consultar los productos disponibles.
  3. Procesa y muestra en consola los detalles principales de cada producto (identificador, nombre, estado público y asociatividad con el observatorio).

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Auditoría y Listado de Recursos
──────────────────────────────────────────────────────────────────────────────

  • Facilita la supervisión y verificación de los productos registrados en la plataforma, permitiendo comprobar rápidamente sus metadatos y su correcta vinculación.

Prerequisito:
    Haber ejecutado previamente los scripts de creación de productos para contar con registros en el sistema.

Ejecutar:
    python tutorial-jub/v2/05_lista_productos_v2.py
"""

import json
import os
import requests

JUB_URL = os.environ.get("JUB_API_URL", "http://localhost:5000")
API_BASE_V2 = f"{JUB_URL}/api/v2"
HEADERS = {"Content-Type": "application/json"}

USERNAME = os.environ.get("JUB_USERNAME", "invitado")
PASSWORD = os.environ.get("JUB_PASSWORD", "invitado")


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
    print(" LISTANDO PRODUCTOS EN JUB V2 ")

    try:
        token = obtener_token()
        headers_auth = {**HEADERS, "Authorization": f"Bearer {token}"}

        section("Consultando listado de productos")
        res = requests.get(f"{API_BASE_V2}/products", headers=headers_auth)

        if res.status_code == 200:
            products = res.json()
            product_list = products if isinstance(products, list) else products.get("products", [])
            
            print(f"  [✓] Petición exitosa. Se encontraron {len(product_list)} productos:\n")
            
            for p in product_list:
                print(f"    - ID: {p.get('product_id')}")
                print(f"      Nombre: {p.get('name')}")
                print(f"      Título: {p.get('title', 'N/A')}")
                print(f"      Público: {p.get('public', 'N/A')}")
                print(f"      Observatory ID: {p.get('observatory_id', 'N/A')}")
                print(f"      {'-'*40}")
        else:
            print(f"  [✗] Error al listar productos: {res.status_code} - {res.text}")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()