"""
Tutorial JUB — Preparación de datos / 02: Generar catálogos y DataRecords
==========================================================================

Este script lee muestra_benceno.csv y produce dos archivos JSON listos para
enviarse a JUB en el paso siguiente:

  catalogs.json      → lista de CatalogCreateDTO
  data_records.json  → lista de DataRecord (uno por fila del CSV)

──────────────────────────────────────────────────────────────────────────────
PATRÓN GENERAL — cómo adaptar a tu propio CSV
──────────────────────────────────────────────────────────────────────────────

Para cada DIMENSIÓN de tu CSV crea una función build_X_catalog(rows) → dict
que devuelva un dict con esta forma:

    {
        "name"        : "Nombre del catálogo",
        "value"       : "CLAVE_UNICA",          # UPPER_SNAKE
        "catalog_type": "SPATIAL|TEMPORAL|INTEREST|OBSERVABLE|REFERENCE",
        "description" : "Descripción",
        "items"       : [ ... ]                 # lista de CatalogItem dicts
    }

Cada CatalogItem tiene:

    {
        "name"          : "Nombre legible",
        "value"         : "CLAVE_UNICA",        # UPPER_SNAKE
        "code"          : 1,                    # entero único dentro del catálogo
        "value_type"    : "STRING|INTEGER|FLOAT|DATETIME",
        "description"   : "...",
        "temporal_value": None,                 # solo para ítems TEMPORAL (ISO 8601)
        "aliases"       : [ {"value": "...", "value_type": "...", "description": "..."} ],
        "children"      : [ ... ]              # sub-ítems (jerarquías)
    }

Reglas de diseño:
  - SPATIAL   → árbol; la raíz suele ser el país
  - TEMPORAL  → plano; un ítem por período (año, mes, etc.)
  - INTEREST  → plano o árbol; clasifica QUÉ se mide
  - REFERENCE  → plano; valores normativos o de referencia con unidades como aliases

Para los DataRecords, el mapeo es:
  - spatial_id             → 'value' del CatalogItem del lugar (ej. "MX_01_001")
                             El paso 04 lo resuelve al catalog_item_id interno de JUB.
  - temporal_id            → ISO 8601 datetime (ej. "2004-01-01T00:00:00+00:00")
  - interest_ids           → 'values' de CatalogItems (ej. "BENCENO") más flags libres
                             El paso 04 reemplaza los values con catálogo por su ID.
  - numerical_interest_ids → dict str→float (mediciones numéricas)
  - raw_payload            → fila completa del CSV

Ejecutar:
    python tutorial-jub/preparacion_datos/02_generar_catalogos.py
"""

import csv
import datetime
import json
import re
import uuid
from collections import defaultdict
from pathlib import Path

CSV_PATH         = Path("data.prtr20042022.csv")
CATALOGS_OUT     = Path("catalogs.json")
DATA_RECORDS_OUT = Path("data_records.json")

SOURCE_ID = "src_benceno_retc"   # ID que usará el DataSource en JUB


# ── Utilidades ────────────────────────────────────────────────────────────────

def to_upper_snake(text: str) -> str:
    """Convierte cualquier texto a UPPER_SNAKE_CASE para usar como 'value'."""
    text = re.sub(r"([a-z])([A-Z])", r"\1_\2", text)
    text = re.sub(r"[^A-Za-z0-9]+", "_", text)
    return text.upper().strip("_")


def alias(value: str, value_type: str, description: str = "") -> dict:
    return {"value": value, "value_type": value_type, "description": description}


def catalog_item(
    name: str,
    value: str,
    code: int,
    value_type: str = "STRING",
    description: str = "",
    aliases: list[dict] | None = None,
    children: list[dict] | None = None,
    temporal_value: str | None = None,
) -> dict:
    return {
        "name"          : name,
        "value"         : to_upper_snake(value),
        "code"          : code,
        "value_type"    : value_type,
        "description"   : description,
        "temporal_value": temporal_value,
        "aliases"       : aliases or [],
        "children"      : children or [],
    }


def catalog(
    name: str,
    value: str,
    catalog_type: str,
    description: str = "",
    items: list[dict] | None = None,
) -> dict:
    return {
        "name"        : name,
        "value"       : to_upper_snake(value),
        "catalog_type": catalog_type,
        "description" : description,
        "items"       : items or [],
    }


# ── Catálogo 1: SPATIAL — México → Estado → Municipio (Con Padding) ──────────

def build_spatial_catalog(rows: list[dict]) -> dict:
    states: dict[str, dict] = {}
    for row in rows:
        s_code = row.get("cve_ent", "").strip().zfill(2)
        s_name = row.get("estado", "").strip()
        m_code = row.get("cve_mun", "").strip().zfill(3)
        m_name = row.get("municipio", "").strip() 

        if not s_code or not m_code or s_code == "00":
            continue 
            
        if s_code not in states:
            states[s_code] = {"name": s_name, "municipios": {}}
        if m_code:
            states[s_code]["municipios"][m_code] = m_name
        
    state_items = []
    for s_code in sorted(states.keys()):
        s_data = states[s_code]
        s_name = s_data["name"]

        mun_items = [
            catalog_item(
                name        = m_name,
                value       = f"MX_{s_code}_{m_code}",
                code        = int(m_code) if m_code.isdigit() else 0,
                description = f"Municipio de {m_name}, {s_name}",
                aliases     = [
                    alias(m_code, "NUMBER", "Clave INEGI del municipio"),
                    alias(m_name, "STRING", "Nombre oficial"),
                    alias(to_upper_snake(m_name), "STRING", "Nombre en UPPER_SNAKE"),
                ],
            )
            for m_code, m_name in sorted(s_data["municipios"].items())
        ]

        state_items.append(catalog_item(
            name        = s_name,
            value       = f"MX_{s_code}",
            code        = int(s_code) if s_code.isdigit() else 0,
            description = f"Estado de {s_name}, México",
            aliases     = [
                alias(s_code, "NUMBER", "Clave INEGI del estado"),
                alias(s_name, "STRING", "Nombre oficial"),
                alias(to_upper_snake(s_name), "STRING", "Nombre en UPPER_SNAKE"),
            ],
            children    = mun_items,
        ))

    mexico = catalog_item(
        name        = "México",
        value       = "MX",
        code        = 0,
        description = "República Mexicana",
        aliases     = [
            alias("MEX", "STRING", "Código ISO 3166-1 alpha-3"),
            alias("484", "NUMBER", "Código numérico ISO 3166-1"),
        ],
        children    = state_items,
    )

    return catalog(
        name         = "Dimensión Espacial — México",
        value        = "SPATIAL_MX",
        catalog_type = "SPATIAL",
        description  = "Jerarquía geográfica: País → Estado → Municipio (fuente: INEGI)",
        items        = [mexico],
    )


# ── Catálogo 2: TEMPORAL — Años de reporte ───────────────────────────────────

def build_temporal_catalog(rows: list[dict]) -> dict:
    years = sorted({int(row["anio"].strip()) for row in rows if row.get("anio", "").strip().isdigit()})

    year_items = [
        catalog_item(
            name           = str(year),
            value          = f"Y{year}",
            code           = year,
            value_type     = "DATETIME",
            temporal_value = datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc).isoformat(),
            description    = f"Año de reporte {year}",
            aliases        = [
                alias(str(year), "NUMBER", "Año como entero"),
                alias(f"AÑO_{year}", "STRING", "Etiqueta en español"),
                alias(f"YEAR_{year}", "STRING", "Etiqueta en inglés"),
            ],
        )
        for year in years
    ]

    return catalog(
        name         = "Dimensión Temporal — Años de Reporte",
        value        = "TEMPORAL_ANIO",
        catalog_type = "TEMPORAL",
        description  = "Años calendario presentes en los reportes de emisiones RETC",
        items        = year_items,
    )


# ── Catálogo 3: INTEREST — Sustancias químicas (Basado en CAS para evitar colisiones)

def build_sustancia_catalog(rows: list[dict]) -> dict:
    sustancias: dict[str, dict] = {}
    for row in rows:
        cas   = row.get("cas", "").strip()         
        name  = row.get("sustancia", "").strip()   
        grupo = row.get("iarc_group", "").strip()   
        
        if cas and cas not in sustancias:
            sustancias[cas] = {"name": name, "grupo_iarc": grupo}

    sust_items = []
    for i, (cas, data) in enumerate(sorted(sustancias.items()), start=1):
        clean_cas = cas.replace("-", "_")
        sust_items.append(
            catalog_item(
                name        = data["name"],
                value       = f"CAS_{clean_cas}",  # Identificador único basado en CAS
                code        = i,
                description = f"{data['name']} — CAS {cas}, Grupo IARC {data['grupo_iarc']}",
                aliases     = [
                    alias(cas, "STRING", "Número CAS"),
                    alias(f"IARC_{data['grupo_iarc']}", "STRING", "Clasificación IARC"),
                    alias(to_upper_snake(data["name"]), "STRING", "Nombre de la sustancia"),
                ],
            )
        )

    return catalog(
        name         = "Sustancias Químicas RETC",
        value        = "SUSTANCIA_RETC",
        catalog_type = "INTEREST",
        description  = "Sustancias químicas reportadas en el RETC con CAS y grupo IARC",
        items        = sust_items,
    )


# ── Catálogo 4: REFERENCE — Umbrales normativos ──────────────────────────────

def build_umbral_catalog(rows: list[dict]) -> dict:
    seen = set()
    umbral_items = []
    code = 1

    for row in rows:
        eyt = row.get("umbral_nom_eyt", "").strip()
        mpu = row.get("umbral_nom_mpu", "").strip()

        if not eyt and not mpu:
            continue
        if (eyt, mpu) in seen:
            continue
        seen.add((eyt, mpu))

        if eyt:
            umbral_items.append(catalog_item(
                name        = f"Umbral NOM-EYT ({eyt} kg/año)",
                value       = f"NOM_EYT_{eyt.replace('.', '_')}",
                code        = code,
                value_type  = "NUMBER",
                description = "Umbral de reporte NOM — Emisiones y Transferencias",
                aliases     = [
                    alias(eyt, "NUMBER", "Valor en kg/año"),
                    alias(f"{eyt} kg/año", "STRING", "Valor con unidad"),
                    alias("NOM_EYT", "STRING", "Clave de norma"),
                ],
            ))
            code += 1

        if mpu:
            umbral_items.append(catalog_item(
                name        = f"Umbral NOM-MPU ({mpu} kg/año)",
                value       = f"NOM_MPU_{mpu.replace('.', '_')}",
                code        = code,
                value_type  = "NUMBER",
                description = "Umbral de reporte NOM — Manejo, Procesamiento y Uso",
                aliases     = [
                    alias(mpu, "NUMBER", "Valor en kg/año"),
                    alias(f"{mpu} kg/año", "STRING", "Valor con unidad"),
                    alias("NOM_MPU", "STRING", "Clave de norma"),
                ],
            ))
            code += 1

    return catalog(
        name         = "Umbrales Normativos NOM-RETC",
        value        = "NOM_UMBRAL_RETC",
        catalog_type = "REFERENCE",
        description  = "Umbrales de reporte obligatorio definidos por la NOM para el RETC",
        items        = umbral_items,
    )


# ── DataRecords — una fila del CSV → un registro JUB ─────────────────────────

def row_to_data_record(row: dict) -> dict:
    s_code = row.get("cve_ent", "").strip().zfill(2)
    m_code = row.get("cve_mun", "").strip().zfill(3)
    spatial_id = f"MX_{s_code}_{m_code}"

    year = int(row["anio"].strip()) if row.get("anio", "").strip().isdigit() else 2004
    temporal_id = datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc).isoformat()
    
    cas    = row.get("cas", "").strip().replace("-", "_").replace(" ", "_")
    iarc   = row.get("iarc_group", "").strip()
    nombre = to_upper_snake(row.get("sustancia", "").strip())
    
    interest_ids = [f"CAS_{cas}", nombre, f"IARC_{iarc}"]

    if row.get("umbral_nom_eyt_excede", "").strip().upper() == "TRUE":
        interest_ids.append("EXCEDE_NOM_EYT")
    if row.get("umbral_nom_mpu_excede", "").strip().upper() == "TRUE":
        interest_ids.append("EXCEDE_NOM_MPU")

    numeric_cols = {
        "EM_AGUA"           : "em_agua",
        "EM_AIRE"           : "em_aire",
        "EM_SUELO"          : "em_suelo",
        "TR_ALCANTARILLADO" : "tr_alcantarillado",
        "TR_COPROCESAMIENTO": "tr_coprocesamiento",
        "TR_DISPFINAL"      : "tr_dispfinal",
        "TR_INCINERACION"   : "tr_incineracion",
        "TR_OTROS"          : "tr_otros",
        "TR_RECICLADO"      : "tr_reciclado",
        "TR_REUTILIZACION"  : "tr_reutilizacion",
        "TR_TRATAMIENTO"    : "tr_tratamiento",
        "LAT"               : "lat",
        "LNG"               : "lng",
    }
    
    numerical = {}
    for jub_key, csv_col in numeric_cols.items():
        raw = row.get(csv_col, "").strip()
        if raw and raw != "-1" and raw != "":
            try:
                numerical[jub_key] = float(raw)
            except ValueError:
                pass

    return {
        "record_id"              : f"rec_{uuid.uuid4().hex[:10]}",
        "source_id"              : SOURCE_ID,
        "spatial_id"             : spatial_id,
        "temporal_id"            : temporal_id,
        "interest_ids"           : interest_ids,
        "numerical_interest_ids" : numerical,
        "raw_payload"            : dict(row),
    }    


# ── Main ──────────────────────────────────────────────────────────────────────

def count_items(items: list[dict]) -> int:
    return sum(1 + count_items(i.get("children", [])) for i in items)


def main():
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = []
        for row in reader:
            clean_row = {k.strip().lower(): v for k, v in row.items() if k is not None}
            rows.append(clean_row)
    print(f"CSV cargado: {len(rows)} filas\n")

    catalogs = [
        build_spatial_catalog(rows),
        build_temporal_catalog(rows),
        build_sustancia_catalog(rows),
        build_umbral_catalog(rows),
    ]

    CATALOGS_OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(CATALOGS_OUT, "w", encoding="utf-8") as f:
        json.dump(catalogs, f, ensure_ascii=False, indent=2)

    print(f"catalogs.json  → {CATALOGS_OUT}")
    for c in catalogs:
        n = count_items(c["items"])
        print(f"  [{c['catalog_type']:<12}] {c['name']:<45} {n:>3} ítem(s)")

    records = [row_to_data_record(row) for row in rows]

    with open(DATA_RECORDS_OUT, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    print(f"\ndata_records.json → {DATA_RECORDS_OUT}")
    print(f"  {len(records)} registros generados")

    sample = records[0]
    print(f"\n── Ejemplo de DataRecord (fila 1) ──────────────────")
    print(f"  record_id              : {sample['record_id']}")
    print(f"  spatial_id             : {sample['spatial_id']}")
    print(f"  temporal_id            : {sample['temporal_id']}")
    print(f"  interest_ids           : {sample['interest_ids']}")
    print(f"  numerical_interest_ids : {list(sample['numerical_interest_ids'].keys())}")


if __name__ == "__main__":
    main()