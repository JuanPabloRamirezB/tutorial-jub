# Preparación de datos para JUB

Esta carpeta contiene los pasos de **preparación offline** — no requieren
conexión a JUB. Leen el CSV, analizan su estructura y generan los archivos
JSON que los pasos 03-06 del tutorial enviarán a la API.

El ejemplo usa `emisiones_benceno.csv` — datos del RETC (Registro de
Emisiones y Transferencia de Contaminantes), México, 2004-2014.

---

## Archivos

| Archivo | Descripción |
|---|---|
| `01_analizar_csv.py` | Explora cualquier CSV y sugiere cómo mapearlo a JUB |
| `02_generar_catalogos.py` | Genera `catalogs.json` y `data_records.json` |
| `catalogs.json` | Generado por el paso 02 — 4 catálogos listos para JUB |
| `data_records.json` | Generado por el paso 02 — 1048 records en formato STORI |
| `emisiones_benceno.csv` | Dataset de ejemplo |

---

## Paso 01 — Analizar CSV

**Script:** `01_analizar_csv.py`
**Requiere JUB:** No

Lee cualquier CSV e imprime un reporte de cada columna:

- Tipo inferido: `NUMERIC`, `YEAR`, `BOOLEAN`, `STRING`
- Número de valores únicos y ratio de cardinalidad
- Sugerencia de mapeo a JUB: Catálogo SPATIAL / TEMPORAL / INTEREST /
  REGULATORY, o medición numérica, o raw_payload

```
  Columna                             Tipo      Únicos   Ratio  Sugerencia JUB
  ─────────────────────────────────── ───────── ───────  ─────  ────────────────────
  estado_cve_ent                      NUMERIC        32    3%   → Catálogo SPATIAL
  estado_nombre                       STRING         32    3%   → Catálogo SPATIAL
  sustancia_cas                       STRING          1    0%   → Catálogo INTEREST
  anio                                YEAR           11    1%   → Catálogo TEMPORAL
  cantidad_kg                         NUMERIC      1048  100%   → numerical_interest_ids
  umbral_nom_eyt_excede               BOOLEAN         2    0%   → interest_ids (flag)
```

**Sirve para:** entender el CSV antes de escribir el mapeo del paso 02.
**Produce:** solo reporte en consola.

```bash
python tutorial-jub/preparacion_datos/01_analizar_csv.py
# Para otro CSV:
python tutorial-jub/preparacion_datos/01_analizar_csv.py mi_archivo.csv
```

---

## Paso 02 — Generar catálogos y DataRecords

**Script:** `02_generar_catalogos.py`
**Requiere JUB:** No

Lee el CSV y construye dos archivos JSON con el formato exacto que espera la API de JUB.

### `catalogs.json` — 4 catálogos de clasificación

Cada catálogo describe una dimensión de los datos:

| Catálogo | Tipo | Ítems | Qué clasifica |
|---|---|---|---|
| Dimensión Espacial — México | `SPATIAL` | 196 (país → estado → municipio) | Dónde ocurrió la emisión |
| Dimensión Temporal — Años | `TEMPORAL` | 11 (2004-2014) | Cuándo fue reportada |
| Sustancias Químicas RETC | `INTEREST` | 1 (Benceno) | Qué sustancia se emitió |
| Umbrales Normativos NOM | `REGULATORY` | 2 (EYT, MPU) | Qué umbral aplica |

Cada ítem tiene `name`, `value` (UPPER_SNAKE), `code`, `aliases` y opcionalmente `children`.
Los alias permiten buscar un ítem por su código INEGI, CAS, o nombre en otro formato.

### `data_records.json` — 1048 DataRecords

Cada fila del CSV se convierte en un record con el modelo STORI:

```json
{
  "record_id": "rec_a1b2c3d4e5",
  "source_id": "src_benceno_retc",
  "spatial_id": "MX_01_001",
  "temporal_id": "2004-01-01T00:00:00+00:00",
  "interest_ids": ["CAS_71-43-2", "IARC_1", "SUST_BENCENO"],
  "numerical_interest_ids": {
    "CANTIDAD_KG": 3.0,
    "UMBRAL_NOM_EYT": 500.0
  },
  "raw_payload": { ... fila original completa ... }
}
```

Los valores en `interest_ids` coinciden con los `value` de los CatalogItems
definidos en `catalogs.json`, lo que los hace filtrables por el DSL de JUB.

**Sirve para:** preparar y validar los datos antes de enviarlos a JUB.
**Produce:** `catalogs.json` y `data_records.json`.
**Siguiente paso:** el paso 03 del tutorial (`03_observatory.py`) sube el
`catalogs.json` a JUB; el paso 04 sube el `data_records.json`.

```bash
python tutorial-jub/preparacion_datos/02_generar_catalogos.py
```

---

## Cómo adaptar a tu propio CSV

### 1. Identificar dimensiones

Ejecuta el paso 01 sobre tu CSV. Las columnas con cardinalidad baja
(pocos valores únicos) son candidatas a catálogo:

| Columna | Cardinalidad | Catálogo sugerido |
|---|---|---|
| Geográfica (estado, municipio) | Baja | `SPATIAL` |
| Año o fecha | Baja-media | `TEMPORAL` |
| Categoría temática | Baja-media | `INTEREST` |
| Norma o límite | Baja | `REGULATORY` |
| Número continuo (medición) | Alta | `numerical_interest_ids` |
| Texto libre | Alta | `raw_payload` |

### 2. Crear los catálogos

En `02_generar_catalogos.py`, escribe una función `build_X_catalog(rows)`
por cada dimensión. El patrón es siempre el mismo:

```python
def build_mi_catalogo(rows):
    valores_unicos = {row["mi_columna"] for row in rows}
    items = [
        catalog_item(name=v, value=to_upper_snake(v), code=i)
        for i, v in enumerate(sorted(valores_unicos), 1)
    ]
    return catalog(name="Mi Catálogo", value="MI_CATALOGO",
                   catalog_type="INTEREST", items=items)
```

### 3. Mapear cada fila a un DataRecord

Define `row_to_data_record(row)` que convierta la fila a STORI:

- `spatial_id` → string que identifica el lugar (ej. `"MX_01_001"`)
- `temporal_id` → ISO 8601 (ej. `"2004-01-01T00:00:00+00:00"`)
- `interest_ids` → lista de strings (valores de CatalogItems)
- `numerical_interest_ids` → `{"CLAVE": float}`

El resto del flujo (pasos 03-06) funciona igual para cualquier dataset.
