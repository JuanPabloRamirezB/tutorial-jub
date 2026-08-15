"""
Tutorial JUB V2 — Actualización de Observatory y Catálogos
========================================================================

Actualiza de forma segura los recursos existentes en la API V2 sin perder relaciones ni registros históricos.

Este paso:
  1. Obtiene un token Bearer activo mediante autenticación con credenciales de usuario.
  2. Envía una petición PUT para actualizar la información básica del Observatory (título, descripción y estado).
  3. Realiza una sincronización en bloque (bulk) de los catálogos existentes utilizando un archivo JSON local.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Actualización
──────────────────────────────────────────────────────────────────────────────

  • Se emplean métodos orientados a modificar propiedades específicas (como PUT en observatorios o bulk upserts) para mantener intactas las asociaciones previas y la integridad de los datos históricos.

Prerequisito:
    Servidor de la API JUB V2 ejecutándose y archivo de catálogos disponible en la ruta especificada.

Ejecutar:
    python tutorial-jub/v2/02_actualizar_observatory_v2.py
"""

import json
import os
from pathlib import Path
import requests

# Configuración y Endpoints de la API V2
JUB_URL = os.environ.get("JUB_API_URL", "http://localhost:5000")
API_BASE_V2 = f"{JUB_URL}/api/v2"
HEADERS = {"Content-Type": "application/json"}

USERNAME = os.environ.get("JUB_USERNAME", "invitado")
PASSWORD = os.environ.get("JUB_PASSWORD", "invitado")

CATALOGS_FILE = Path("../preparacion_datos/catalogs.json")
STATE_FILE = Path(".state.json")

OBSERVATORY_ID = "obs_benceno_retc"


def obtener_token() -> str:
    """Autentica en la API V2 y devuelve el token Bearer activo."""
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
    raise Exception(f"Error de autenticación en V2: {res.text}")


def actualizar_observatory(headers: dict):
    """Actualiza la información del observatory si ya existe (usando PUT /update)."""
    print(f"\n[Actualización] Verificando y actualizando Observatory: {OBSERVATORY_ID}")
    
    update_payload = {
        "title": "Emisiones de Benceno RETC — México 2004-2014 (Actualizado)",
        "description": "Registro actualizado de Emisiones y Transferencia de Contaminantes (RETC).",
        "is_enabled": True
    }
    
    # Endpoint PUT para actualizar sin destruir relaciones previas
    res = requests.put(f"{API_BASE_V2}/observatories/{OBSERVATORY_ID}", json=update_payload, headers=headers)
    
    if res.status_code in [200, 204]:
        print(f"  [✓] Observatory '{OBSERVATORY_ID}' actualizado exitosamente.")
    else:
        print(f"  [i] Respuesta al actualizar observatory: {res.status_code} - {res.text}")


def actualizar_catalogos_existentes(headers: dict):
    """Revisa los catálogos locales y sincroniza/actualiza sus metadatos en la API V2."""
    print("\n[Actualización] Sincronizando catálogos existentes...")
    
    if not CATALOGS_FILE.exists():
        print(f"  [ERROR] No se encontró {CATALOGS_FILE}.")
        return

    with open(CATALOGS_FILE, encoding="utf-8") as f:
        catalogs_data = json.load(f)

    # El bulk assign o un ciclo de actualización por catálogo asegura que se actualicen
    # los metadatos de los catálogos sin tocar los registros históricos vinculados.
    res = requests.post(f"{API_BASE_V2}/observatories/{OBSERVATORY_ID}/catalogs/bulk", json=catalogs_data, headers=headers)
    
    if res.status_code in [200, 201]:
        print(f"  [✓] Catálogos sincronizados y actualizados correctamente en bloque.")
    else:
        print(f"  [i] Aviso en actualización bulk de catálogos: {res.status_code} - {res.text}")


def main():
    print("INICIANDO SCRIPT DE ACTUALIZACIÓN JUB V2 ")
    
    try:
        token = obtener_token()
        headers_auth = {
            **HEADERS,
            "Authorization": f"Bearer {token}"
        }
        
        # Ejecutar rutinas exclusivas de actualización (sin borrados)
        actualizar_observatory(headers_auth)
        actualizar_catalogos_existentes(headers_auth)
        
        print("\n[ÉXITO] Proceso de actualización finalizado de forma segura.")
        
    except Exception as e:
        print(f"\n[ERROR CRÍTICO] Ocurrió un fallo en la actualización: {e}")


if __name__ == "__main__":
    main()