"""
Tutorial JUB V2 — Extracción y Exportación de Records
=====================================================

Consulta y extrae todos los registros asociados a un DataSource específico para exportarlos a un archivo JSON local.

Este paso:
  1. Lee el identificador de fuente (`source_id`) desde el archivo de estado local `.state.json` y autentica en la API V2.
  2. Ejecuta una petición de consulta mediante el DSL al endpoint de la API para recuperar los registros almacenados en el DataSource.
  3. Almacena los resultados obtenidos en un archivo JSON local (`registros_extraidos.json`) para su análisis posterior.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Exportación y Respaldos de Registros
──────────────────────────────────────────────────────────────────────────────

  • Permite recuperar volúmenes masivos de datos procesados e indexados en el sistema mediante consultas filtradas, facilitando la portabilidad y el análisis externo de la información.

Prerequisito:
    Haber ejecutado previamente los pasos de ingesta de datos para contar con un DataSource con registros activos.

Ejecutar:
    python tutorial-jub/v2/04_lista_datasources_v2.py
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
OUTPUT_FILE = Path("registros_extraidos.json")


def obtener_token() -> str:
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
    print("EXTRACCIÓN DE RECORDS DESDE JUB V2 ")

    if not STATE_FILE.exists():
        print("[ERROR] No se encontró .state.json. ¿Ya tienes un source_id registrado?")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)

    source_id = state.get("source_id")
    if not source_id:
        print("[ERROR] No se encontró 'source_id' en .state.json.")
        return

    try:
        token = obtener_token()
        headers_auth = {
            **HEADERS,
            "Authorization": f"Bearer {token}"
        }

        print(f"  Extrayendo registros del DataSource: {source_id}")

        # Realizamos una consulta vacía o general para obtener todo el contenido
        # Ajustamos el límite para asegurar que traemos un volumen grande
        query_payload = {
            "query": "jub.v1.FILTER(source_id == 'src_b920571e83cc')",
            "limit": 1000, 
            "skip": 0
        }

        url_query = f"{API_BASE_V2}/datasources/{source_id}/query"
        res = requests.post(url_query, json=query_payload, headers=headers_auth)

        if res.status_code == 200:
            records = res.json()
            
            # Guardar en archivo local
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                json.dump(records, f, indent=2, ensure_ascii=False)
                
            print(f"  [✓] Se han extraído {len(records)} registros.")
            print(f"  [✓] Datos guardados en: {OUTPUT_FILE}")
        else:
            print(f"  [✗] Error al extraer: {res.status_code} - {res.text}")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()