"""
Tutorial JUB V2 — Ingesta de DataSources y Consultas de Records
===============================================================

Registra fuentes de datos, realiza la ingesta masiva de registros mapeados y ejecuta consultas mediante el DSL de la API V2.

Este paso:
  1. Registra o recupera el DataSource en el endpoint `/api/v2/datasources` usando una configuración predefinida.
  2. Mapea los identificadores locales utilizando el índice guardado en `.state.json` y realiza una carga masiva de registros.
  3. Ejecuta una consulta de prueba sobre los registros indexados a través del endpoint de consultas de la API V2 y actualiza el archivo de estado con el ID del recurso.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Ingesta Masiva y Consultas con DSL
──────────────────────────────────────────────────────────────────────────────

  • Permite asociar registros analíticos a una fuente de datos estructurada, relacionándolos con dimensiones espaciales y temáticas previamente indexadas para su posterior filtrado y recuperación.

Prerequisito:
    Haber ejecutado los pasos previos de indexación y contar con el archivo `data_records.json` y `.state.json`.

Ejecutar:
    python tutorial-jub/v2/04_crear_datasources_v2.py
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

DATA_RECORDS_FILE = Path("../preparacion_datos/data_records.json")
STATE_FILE = Path(".state.json")

DATASOURCE_PAYLOAD = {
    "name": "Conntaminacion de Aire",
    "description": "Contaminacion, 2004-2014.",
    "format": "csv",
    "connection_uri": "file://tutorial-jub/preparacion_datos/emisiones_benceno.csv",
}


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
    print("── INICIANDO INGESTA Y CONSULTA DE DATASOURCES V2 ──")

    if not STATE_FILE.exists() or not DATA_RECORDS_FILE.exists():
        print(f"[ERROR] No se encontró el archivo de estado o data_records.json. Ejecuta los pasos previos.")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)

    with open(DATA_RECORDS_FILE, encoding="utf-8") as f:
        records = json.load(f)

    item_index = state.get("item_index", {})

    try:
        token = obtener_token()
        headers_auth = {
            **HEADERS,
            "Authorization": f"Bearer {token}"
        }

        # 1. Registrar DataSource mediante POST /api/v2/datasources
        section("1. Registrar DataSource")
        res = requests.post(f"{API_BASE_V2}/datasources", json=DATASOURCE_PAYLOAD, headers=headers_auth)
        
        source_id = None
        if res.status_code in [200, 201]:
            source_id = res.json().get("source_id")
            print(f"  [✓] DataSource creado exitosamente. ID: {source_id}")
        else:
            print(f"  [i] Es posible que ya exista. Intentando recuperar listado... Responde: {res.text}")
            list_res = requests.get(f"{API_BASE_V2}/datasources", headers=headers_auth)
            if list_res.status_code == 200:
                for ds in list_res.json():
                    if ds.get("name") == DATASOURCE_PAYLOAD["name"]:
                        source_id = ds.get("source_id")
                        print(f"  [✓] DataSource recuperado del sistema. ID: {source_id}")
                        break
        
        if not source_id:
            print("[ERROR] No se pudo obtener un source_id válido.")
            return

        # 2. Ingestar Records mediante POST /api/v2/datasources/{source_id}/records
        section("2. Ingesta masiva de Records")
        
        # Mapear los valores legibles por los IDs internos del índice guardado en state.json
        for rec in records:
            rec["source_id"] = source_id
            rec["spatial_id"] = item_index.get(rec["spatial_id"], rec["spatial_id"])
            rec["interest_ids"] = [
                item_index.get(iid, iid) for iid in rec.get("interest_ids", [])
            ]

        print(f"  Enviando {len(records)} registros a la API...")
        ingest_res = requests.post(f"{API_BASE_V2}/datasources/{source_id}/records", json=records, headers=headers_auth)
        
        if ingest_res.status_code in [200, 201]:
            print(f"  [✓] Ingesta de registros completada con éxito.")
        else:
            print(f"  [✗] Error en la ingesta: {ingest_res.status_code} - {ingest_res.text}")

        # 3. Consultar Records mediante POST /api/v2/datasources/{source_id}/query
        section("3. Consultar Records con el DSL")
        
        # Ejemplo de consulta usando el DSL de JUB (ej. buscando registros de BENCENO)
        query_payload = {
            "query": "jub.v1.VI(BENCENO)",
            "limit": 5,
            "skip": 0
        }
        
        query_res = requests.post(f"{API_BASE_V2}/datasources/{source_id}/query", json=query_payload, headers=headers_auth)
        
        if query_res.status_code == 200:
            query_results = query_res.json()
            print(f"  [✓] Consulta ejecutada con éxito. Resultados obtenidos: {len(query_results) if isinstance(query_results, list) else 'OK'}")
            print(json.dumps(query_results[:2] if isinstance(query_results, list) else query_results, indent=2, ensure_ascii=False))
        else:
            print(f"  [✗] Error al consultar: {query_res.status_code} - {query_res.text}")

        # Actualizar el archivo de estado con el source_id
        state["source_id"] = source_id
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        print(f"\n[ÉXITO] Archivo {STATE_FILE} actualizado con el source_id.")

    except Exception as e:
        print(f"\n[ERROR CRÍTICO]: {e}")


if __name__ == "__main__":
    main()