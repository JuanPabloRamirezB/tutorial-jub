"""
Tutorial JUB V2 — Consultas y Verificación de lo Indexado
=========================================================

Consulta el estado de los observatorios, los catálogos enlazados y sus detalles completos desde la API V2 utilizando un archivo de estado local.

Este paso:
  1. Carga la configuración de identificación y el ID del observatorio desde el archivo `.state.json`.
  2. Obtiene un token Bearer activo mediante autenticación con credenciales.
  3. Ejecuta peticiones GET a la API V2 para listar los observatorios, consultar los detalles específicos del observatorio activo y mostrar los catálogos vinculados.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Verificación de Recursos Indexados
──────────────────────────────────────────────────────────────────────────────

  • Se aprovecha la persistencia de estado para realizar consultas dirigidas a los endpoints de la API V2, asegurando que los recursos creados y enlazados respondan correctamente.

Prerequisito:
    Haber ejecutado previamente el script de creación del Observatory para generar el archivo `.state.json`.

Ejecutar:
    python tutorial-jub/v2/02_lista_observatory_v2.py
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
    """Autentica y obtiene el token Bearer."""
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
    print(" INICIANDO CONSULTAS EN JUB V2 ")

    if not STATE_FILE.exists():
        print(f"[ERROR] No se encontró el archivo de estado {STATE_FILE}. Ejecuta primero el paso anterior.")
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

        # 1. Listar todos los observatorios
        section("1. Listado general de Observatorios")
        res = requests.get(f"{API_BASE_V2}/observatories", headers=headers_auth)
        if res.status_code == 200:
            observatories = res.json()
            print(f"  Total encontrados: {len(observatories)}")
            for obs in observatories:
                print(f"    - ID: {obs.get('observatory_id')} | Título: {obs.get('title')}")

        # 2. Consultar detalle del observatorio actual
        section(f"2. Detalle del Observatory: {observatory_id}")
        res = requests.get(f"{API_BASE_V2}/observatories/{observatory_id}", headers=headers_auth)
        if res.status_code == 200:
            obs_detail = res.json()
            print(f"    - ID          : {obs_detail.get('observatory_id')}")
            print(f"    - Título      : {obs_detail.get('title')}")
            print(f"    - Descripción : {obs_detail.get('description')}")
            print(f"    - Habilitado  : {obs_detail.get('is_enabled')}")

        # 3. Listar catálogos enlazados al observatorio
        section(f"3. Catálogos enlazados al Observatory")
        res = requests.get(f"{API_BASE_V2}/observatories/{observatory_id}/catalogs", headers=headers_auth)
        if res.status_code == 200:
            catalogs = res.json()
            print(f"  Catálogos vinculados: {len(catalogs) if isinstance(catalogs, list) else catalogs}")
            print(json.dumps(catalogs, indent=2, ensure_ascii=False))
        else:
            print(f"  Respuesta: {res.text}")

        print("\n Consultas finalizadas con éxito ")

    except Exception as e:
        print(f"\n[ERROR] Ocurrió un fallo al consultar: {e}")


if __name__ == "__main__":
    main()