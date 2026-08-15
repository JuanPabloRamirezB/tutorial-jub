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

CSV_PATH          = Path("../preparacion_datos/emisiones_benceno.csv")
CATALOGS_OUT      = Path("../preparacion_datos/catalogs.json")
DATA_RECORDS_OUT  = Path("../preparacion_datos/data_records.json")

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


# ── Catálogo 1: SPATIAL — México → Estado → Municipio ────────────────────────
#
# PATRÓN: catálogo jerárquico de 3 niveles.
# Aplica a cualquier CSV con columnas de región geográfica anidadas
# (país/estado/municipio, región/departamento/ciudad, etc.)

def build_spatial_catalog(rows: list[dict]) -> dict:
    # Recopilar estados y municipios únicos
    states: dict[str, dict] = {}
    for row in rows:
        s_code = row["estado_cve_ent"].strip()
        s_name = row["estado_nombre"].strip()
        m_code = row["municipio_cve_mun"].strip()
        m_name = row["municipio_nombre"].strip()

        if s_code not in states:
            states[s_code] = {"name": s_name, "municipios": {}}
        states[s_code]["municipios"][m_code] = m_name

    # Construir ítems de estado con sus municipios como children
    state_items = []
    for s_code, s_data in sorted(states.items(), key=lambda x: int(x[0])):
        s_name = s_data["name"]

        mun_items = [
            catalog_item(
                name        = m_name,
                value       = f"MX_{s_code}_{m_code}",
                code        = int(m_code),
                description = f"Municipio de {m_name}, {s_name}",
                aliases     = [
                    alias(m_code,              "NUMBER", "Clave INEGI del municipio"),
                    alias(m_name,              "STRING", "Nombre oficial"),
                    alias(to_upper_snake(m_name), "STRING", "Nombre en UPPER_SNAKE"),
                ],
            )
            for m_code, m_name in sorted(s_data["municipios"].items(), key=lambda x: int(x[0]))
        ]

        state_items.append(catalog_item(
            name        = s_name,
            value       = f"MX_{s_code}",
            code        = int(s_code),
            description = f"Estado de {s_name}, México",
            aliases     = [
                alias(s_code,              "NUMBER", "Clave INEGI del estado"),
                alias(s_name,              "STRING", "Nombre oficial"),
                alias(to_upper_snake(s_name), "STRING", "Nombre en UPPER_SNAKE"),
            ],
            children    = mun_items,
        ))

    # Raíz: México envuelve todos los estados
    mexico = catalog_item(
        name        = "México",
        value       = "MX",
        code        = 0,
        description = "República Mexicana",
        aliases     = [
            alias("MEX", "STRING",  "Código ISO 3166-1 alpha-3"),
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
#
# PATRÓN: catálogo plano de períodos.
# Aplica a cualquier CSV con columna de año, mes, fecha, etc.
# El campo 'temporal_value' acepta un ISO 8601 datetime string.

def build_temporal_catalog(rows: list[dict]) -> dict:
    years = sorted({int(row["anio"].strip()) for row in rows})

    year_items = [
        catalog_item(
            name           = str(year),
            value          = f"Y{year}",
            code           = year,
            value_type     = "DATETIME",
            temporal_value = datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc).isoformat(),
            description    = f"Año de reporte {year}",
            aliases        = [
                alias(str(year),      "NUMBER", "Año como entero"),
                alias(f"AÑO_{year}",  "STRING",  "Etiqueta en español"),
                alias(f"YEAR_{year}", "STRING",  "Etiqueta en inglés"),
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


# ── Catálogo 3: INTEREST — Sustancias químicas ───────────────────────────────
#
# PATRÓN: catálogo plano de dimensiones de interés.
# Aplica a cualquier CSV con una columna de categoría temática
# (sustancias, enfermedades, tipos de emisión, etc.)
# Los 'aliases' son formas alternativas de referirse al mismo ítem
# (código CAS, clasificación IARC, nombre en otro idioma, etc.)

def build_sustancia_catalog(rows: list[dict]) -> dict:
    # Recopilar sustancias únicas por CAS
    sustancias: dict[str, dict] = {}
    for row in rows:
        cas   = row["sustancia_cas"].strip()
        name  = row["sustancia_nombre"].strip()
        grupo = row["sustancia_grupo_iarc"].strip()
        if cas not in sustancias:
            sustancias[cas] = {"name": name, "grupo_iarc": grupo}

    sust_items = [
        catalog_item(
            name        = data["name"],
            value       = to_upper_snake(data["name"]),
            code        = i,
            description = f"{data['name']} — CAS {cas}, Grupo IARC {data['grupo_iarc']}",
            aliases     = [
                alias(cas,                       "STRING", "Número CAS"),
                alias(f"IARC_{data['grupo_iarc']}", "STRING", "Clasificación IARC"),
                alias(data["name"].lower(),      "STRING", "Nombre en minúsculas"),
            ],
        )
        for i, (cas, data) in enumerate(sorted(sustancias.items()), start=1)
    ]

    return catalog(
        name         = "Sustancias Químicas RETC",
        value        = "SUSTANCIA_RETC",
        catalog_type = "INTEREST",
        description  = "Sustancias químicas reportadas en el RETC con CAS y grupo IARC",
        items        = sust_items,
    )


# ── Catálogo 4: REFERENCE — Umbrales normativos ──────────────────────────────
#
# PATRÓN: catálogo plano de valores normativos o de referencia.
# Aplica a cualquier CSV con columnas de límites, normas o rangos.
# Los aliases guardan el valor numérico con unidad para trazabilidad.

def build_umbral_catalog(rows: list[dict]) -> dict:
    seen = set()
    umbral_items = []
    code = 1

    for row in rows:
        eyt = row["umbral_nom_eyt"].strip()
        mpu = row["umbral_nom_mpu"].strip()
        if (eyt, mpu) in seen:
            continue
        seen.add((eyt, mpu))

        umbral_items.append(catalog_item(
            name        = f"Umbral NOM-EYT ({eyt} kg/año)",
            value       = f"NOM_EYT_{eyt}",
            code        = code,
            value_type  = "NUMBER",
            description = "Umbral de reporte NOM — Emisiones y Transferencias",
            aliases     = [
                alias(eyt,             "NUMBER",  "Valor en kg/año"),
                alias(f"{eyt} kg/año", "STRING", "Valor con unidad"),
                alias("NOM_EYT",       "STRING", "Clave de norma"),
            ],
        ))
        code += 1

        umbral_items.append(catalog_item(
            name        = f"Umbral NOM-MPU ({mpu} kg/año)",
            value       = f"NOM_MPU_{mpu}",
            code        = code,
            value_type  = "NUMBER",
            description = "Umbral de reporte NOM — Manejo, Procesamiento y Uso",
            aliases     = [
                alias(mpu,             "NUMBER",  "Valor en kg/año"),
                alias(f"{mpu} kg/año", "STRING", "Valor con unidad"),
                alias("NOM_MPU",       "STRING", "Clave de norma"),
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
#
# PATRÓN: mapear cada fila a las 4 dimensiones STORI.
# La clave es hacer IDs consistentes con los 'values' de los CatalogItems.

def row_to_data_record(row: dict) -> dict:
    # spatial_id: combinación de claves geográficas → coincide con la jerarquía
    # "MX_{estado}_{municipio}" apunta al municipio dentro de México
    spatial_id = f"MX_{row['estado_cve_ent'].strip()}_{row['municipio_cve_mun'].strip()}"

    # temporal_id: ISO 8601 del 1 de enero del año de reporte
    year       = int(row["anio"].strip())
    temporal_id = datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc).isoformat()

    # interest_ids: deben coincidir con los 'value' de los CatalogItems.
    # El valor principal es el mismo UPPER_SNAKE usado en el catálogo de sustancias.
    cas    = row["sustancia_cas"].strip().replace(" ", "_")
    iarc   = row["sustancia_grupo_iarc"].strip()
    nombre = to_upper_snake(row["sustancia_nombre"].strip())  # → "BENCENO"
    interest_ids = [nombre, f"CAS_{cas}", f"IARC_{iarc}"]

    # Flags booleanos como etiquetas de presencia
    if row.get("umbral_nom_eyt_excede", "").strip().upper() == "TRUE":
        interest_ids.append("EXCEDE_NOM_EYT")
    if row.get("umbral_nom_mpu_excede", "").strip().upper() == "TRUE":
        interest_ids.append("EXCEDE_NOM_MPU")

    # numerical_interest_ids: todas las mediciones numéricas de la fila
    numeric_cols = {
        "CANTIDAD_KG"           : "cantidad_kg",
        "INDEX_KG"              : "index_kg",
        "UMBRAL_NOM_EYT"        : "umbral_nom_eyt",
        "UMBRAL_NOM_MPU"        : "umbral_nom_mpu",
        "UMBRAL_NOM_EYT_INDEX"  : "umbral_nom_eyt_index",
        "UMBRAL_NOM_EYT_RESIDUO": "umbral_nom_eyt_residuo",
        "UMBRAL_NOM_MPU_INDEX"  : "umbral_nom_mpu_index",
        "UMBRAL_NOM_MPU_RESIDUO": "umbral_nom_mpu_residuo",
        "ANIOS_REPORTE"         : "anios_reporte",
    }
    numerical = {}
    for jub_key, csv_col in numeric_cols.items():
        raw = row.get(csv_col, "").strip()
        if raw and raw != "-1":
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
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    print(f"CSV cargado: {len(rows)} filas\n")

    # ── Generar catálogos ─────────────────────────────────────────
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

    # ── Generar DataRecords ───────────────────────────────────────
    records = [row_to_data_record(row) for row in rows]

    with open(DATA_RECORDS_OUT, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

    print(f"\ndata_records.json → {DATA_RECORDS_OUT}")
    print(f"  {len(records)} registros generados")

    # Muestra el primer registro como referencia
    print(f"\n── Ejemplo de DataRecord (fila 1) ──────────────────")
    sample = records[0]
    print(f"  record_id              : {sample['record_id']}")
    print(f"  spatial_id             : {sample['spatial_id']}")
    print(f"  temporal_id            : {sample['temporal_id']}")
    print(f"  interest_ids           : {sample['interest_ids']}")
    print(f"  numerical_interest_ids : {list(sample['numerical_interest_ids'].keys())}")

    print(f"\nSiguiente paso: 03_registrar_en_jub.py")


if __name__ == "__main__":
    main()