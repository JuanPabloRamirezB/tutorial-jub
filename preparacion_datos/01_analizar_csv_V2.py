"""
Tutorial JUB — Preparación de datos / 01: Analizar CSV
========================================================

Antes de preparar catálogos necesitas entender la estructura de tu CSV:
  - ¿Qué columnas tienen pocos valores únicos? → candidatos a CatalogItem
  - ¿Cuáles son numéricas? → van en numerical_interest_ids del DataRecord
  - ¿Hay columnas con fechas o años? → catálogo TEMPORAL
  - ¿Hay jerarquías geográficas? → catálogo SPATIAL

Este script es genérico: apúntalo a cualquier CSV y te dará un reporte.

Ejecutar:
    python tutorial-jub/preparacion_datos/01_analizar_csv.py
    python tutorial-jub/preparacion_datos/01_analizar_csv.py mi_archivo.csv
"""

import csv
import re
import sys
from collections import Counter
from pathlib import Path

# ── Configuración ─────────────────────────────────────────────────────────────

CSV_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    #"emisiones_benceno.csv"
    "data.prtr20042022.csv"
)

# Umbral de cardinalidad para sugerir un catálogo.
# Si una columna tiene menos de este % de valores únicos respecto al total
# de filas, se considera candidata a ser dimensión de catálogo.
CATALOG_CARDINALITY_THRESHOLD = 0.5   # 50 %

# Umbral para detectar columnas de año (rango razonable)
YEAR_MIN = 1900
YEAR_MAX = 2100


# ── Helpers ───────────────────────────────────────────────────────────────────

def is_numeric(value: str) -> bool:
    return bool(re.match(r"^-?\d+(\.\d+)?$", value.strip()))


def is_year(value: str) -> bool:
    try:
        y = int(value.strip())
        return YEAR_MIN <= y <= YEAR_MAX
    except ValueError:
        return False


def infer_column_type(values: list[str]) -> str:
    """Devuelve 'NUMERIC', 'YEAR', 'BOOLEAN', o 'STRING'."""
    non_empty = [v for v in values if v.strip()]
    if not non_empty:
        return "STRING"

    numeric_count = sum(1 for v in non_empty if is_numeric(v))
    bool_count    = sum(1 for v in non_empty if v.strip().upper() in ("TRUE", "FALSE"))
    year_count    = sum(1 for v in non_empty if is_year(v))

    ratio = len(non_empty)
    if bool_count  / ratio > 0.9:
        return "BOOLEAN"
    if year_count  / ratio > 0.9:
        return "YEAR"
    if numeric_count / ratio > 0.8:
        return "NUMERIC"
    return "STRING"

"""
def suggest_catalog_type(col: str, col_type: str, unique_ratio: float) -> str | None:
    
    #Heurística para sugerir si la columna debe ser dimensión de catálogo
    #y de qué tipo.  Devuelve None si no es candidata.
    
    if unique_ratio > CATALOG_CARDINALITY_THRESHOLD:
        return None                   # demasiados valores únicos

    col_lower = col.lower()

    if col_type == "YEAR":
        return "TEMPORAL"

    if any(k in col_lower for k in ("estado", "municipio", "ciudad", "region",
                                     "pais", "state", "city", "country", "spatial")):
        return "SPATIAL"

    if any(k in col_lower for k in ("umbral", "norma", "nom", "limit", "threshold",
                                     "regulatory", "eyt", "mpu")):
        return "REGULATORY"

    if col_type == "STRING":
        return "INTEREST"

    return None 
"""

def suggest_catalog_type(col: str, col_type: str, unique_ratio: float) -> str | None:
    """
    Heurística para sugerir si la columna debe ser dimensión de catálogo
    y de qué tipo.  Devuelve None si no es candidata.
    """
    if unique_ratio > CATALOG_CARDINALITY_THRESHOLD:
        return None                   # demasiados valores únicos

    col_lower = col.lower()

    # Detectar columnas de años/tiempo
    if col_type == "YEAR" or "anio" in col_lower:
        return "TEMPORAL"

    # Actualizaciones de parametros 
    if any(k in col_lower for k in ("estado", "municipio", "ciudad", "region",
                                     "pais", "state", "city", "country", "spatial", 
                                     "cve_ent", "cve_mun", "localidad", "entidad")):
        return "SPATIAL"


    if any(k in col_lower for k in ("umbral", "norma", "nom", "limit", "threshold",
                                     "regulatory", "eyt", "mpu", "iarc", "cas", 
                                     "gruposustancia", "sustancia")):
        return "REGULATORY"

    if col_type == "STRING":
        return "INTEREST"

    return None



# ── Análisis principal ────────────────────────────────────────────────────────

def analyze(csv_path: Path):
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        print("CSV vacío.")
        return

    total     = len(rows)
    columns   = list(rows[0].keys())

    print(f"{'─'*65}")
    print(f"  Archivo : {csv_path.name}")
    print(f"  Filas   : {total}")
    print(f"  Columnas: {len(columns)}")
    print(f"{'─'*65}\n")

    catalog_candidates  = []
    numeric_candidates  = []
    string_candidates   = []

    print(f"  {'Columna':<35} {'Tipo':<9} {'Únicos':>7}  {'Ratio':>6}  Sugerencia JUB")
    print(f"  {'─'*35} {'─'*9} {'─'*7}  {'─'*6}  {'─'*20}")

    for col in columns:
        values      = [r[col] for r in rows]
        non_empty   = [v for v in values if v.strip()]
        unique_vals = set(non_empty)
        unique_count = len(unique_vals)
        unique_ratio = unique_count / total if total else 0
        col_type    = infer_column_type(non_empty)
        suggestion  = suggest_catalog_type(col, col_type, unique_ratio)

        if suggestion:
            catalog_candidates.append((col, col_type, suggestion, unique_count, unique_vals))
            tag = f"→ Catálogo {suggestion}"
        elif col_type in ("NUMERIC", "YEAR"):
            numeric_candidates.append(col)
            tag = "→ numerical_interest_ids"
        elif col_type == "BOOLEAN":
            tag = "→ interest_ids (flag)"
        else:
            string_candidates.append(col)
            tag = "→ raw_payload"

        print(f"  {col:<35} {col_type:<9} {unique_count:>7}  {unique_ratio:>5.0%}  {tag}")

    # ── Detalle de candidatos a catálogo ──────────────────────────
    if catalog_candidates:
        print(f"\n{'─'*65}")
        print("  CANDIDATOS A CATÁLOGO — valores únicos")
        print(f"{'─'*65}")
        for col, col_type, cat_type, count, unique_vals in catalog_candidates:
            sample = sorted(unique_vals)[:8]
            more   = f" … (+{count-8} más)" if count > 8 else ""
            print(f"\n  [{cat_type}] {col}  ({count} valores únicos)")
            print(f"    {', '.join(str(v) for v in sample)}{more}")

    # ── Resumen de mapeo DataRecord ───────────────────────────────
    print(f"\n{'─'*65}")
    print("  MAPEO SUGERIDO PARA DataRecord")
    print(f"{'─'*65}")

    spatial_cols  = [(c, t, s, u, v) for c, t, s, u, v in catalog_candidates if s == "SPATIAL"]
    temporal_cols = [(c, t, s, u, v) for c, t, s, u, v in catalog_candidates if s == "TEMPORAL"]
    interest_cols = [(c, t, s, u, v) for c, t, s, u, v in catalog_candidates
                     if s in ("INTEREST", "REGULATORY")]

    print(f"\n  spatial_id             ← {[c for c,*_ in spatial_cols] or '(ninguno detectado)'}")
    print(f"  temporal_id            ← {[c for c,*_ in temporal_cols] or '(ninguno detectado)'}")
    print(f"  interest_ids           ← {[c for c,*_ in interest_cols] or '(ninguno detectado)'}")
    print(f"  numerical_interest_ids ← {numeric_candidates or '(ninguno)'}")
    print(f"  raw_payload            ← todas las columnas (fila completa)")

    print(f"\n{'─'*65}")
    print("  Siguiente paso: 02_generar_catalogos.py")
    print(f"{'─'*65}\n")


if __name__ == "__main__":
    if not CSV_PATH.exists():
        print(f"Archivo no encontrado: {CSV_PATH}")
        sys.exit(1)
    analyze(CSV_PATH)
