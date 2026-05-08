# Tutorial JUB — Indexación de datos desde CSV

Dame lo

El ejemplo usa datos reales de emisiones de benceno del RETC (Registro de
Emisiones y Transferencia de Contaminantes) en México, 2004-2014.

---

## Estructura del tutorial

```
tutorial-jub/
├── preparacion_datos/          ← Pasos 01-02: sin conexión a JUB
│   ├── 01_analizar_csv.py      ← Explorar cualquier CSV
│   ├── 02_generar_catalogos.py ← Generar los JSON que JUB recibirá
│   ├── catalogs.json           ← Generado por el paso 02
│   ├── data_records.json       ← Generado por el paso 02
│   └── emisiones_benceno.csv   ← Dataset de ejemplo
│
├── 00_conexion.py              ← Verificar acceso a JUB
├── 03_observatory.py           ← Crear observatory + registrar catálogos
├── 04_datasource_y_records.py  ← Registrar datasource + ingestar records
├── 05_products.py              ← Crear products etiquetados
└── 06_consultas.py             ← Explorar lo indexado con el DSL
```

---

## Orden de ejecución

Ejecutar desde `/mnt/d/jub-api/jub-client/`:

```bash
# Preparación (no requiere JUB activo)
python tutorial-jub/preparacion_datos/01_analizar_csv.py
python tutorial-jub/preparacion_datos/02_generar_catalogos.py

# Registro en JUB (requiere JUB en localhost:5000)
python tutorial-jub/00_conexion.py
python tutorial-jub/03_observatory.py
python tutorial-jub/04_datasource_y_records.py
python tutorial-jub/05_products.py
python tutorial-jub/06_consultas.py
```

---

## Qué hace cada paso

### `preparacion_datos/01_analizar_csv.py`
Inspecciona cualquier CSV y produce un reporte de sus columnas:
detecta tipos (numérico, string, booleano, año), cuenta valores únicos y
sugiere qué columnas deberían convertirse en catálogos de JUB y cuáles
irán como mediciones numéricas en los DataRecords.

**Salida:** reporte en consola — sin archivos generados.
**Sirve para:** entender el CSV antes de escribir código de mapeo.
**Conexión con el siguiente:** el reporte indica qué catálogos construir en el paso 02.

---

### `preparacion_datos/02_generar_catalogos.py`
Lee el CSV y construye dos archivos JSON listos para enviarse a JUB:

- **`catalogs.json`** — 4 catálogos de clasificación:
  - `SPATIAL` — jerarquía México → Estado → Municipio (196 ítems)
  - `TEMPORAL` — años de reporte 2004-2014 (11 ítems)
  - `INTEREST` — sustancia Benceno con número CAS y grupo IARC
  - `REGULATORY` — umbrales normativos NOM-EYT y NOM-MPU

- **`data_records.json`** — 1048 registros, uno por fila del CSV,
  cada uno mapeado al modelo STORI de JUB:
  `spatial_id`, `temporal_id`, `interest_ids`, `numerical_interest_ids`, `raw_payload`.

**Salida:** `catalogs.json` y `data_records.json`.
**Sirve para:** preparar los datos fuera de JUB, validarlos antes de enviarlos.
**Conexión con el siguiente:** el paso 03 sube `catalogs.json` y el 04 sube `data_records.json`.

---

### `00_conexion.py`
Verifica que el cliente JUB puede autenticarse y lista los recursos
disponibles: observatories, catálogos, products y services.

**Salida:** resumen en consola de lo que hay en JUB.
**Sirve para:** confirmar credenciales y conectividad antes de empezar.
**Conexión con el siguiente:** si la conexión falla aquí, los pasos 03-06 no funcionarán.

---

### `03_observatory.py`
Punto de entrada al registro en JUB. Hace tres cosas en orden:

1. **Crea el Observatory** `obs_benceno_retc` — el contenedor raíz que
   agrupa todos los catálogos y products de este proyecto.

2. **Registra los 4 catálogos en bulk** (`create_bulk_catalogs_from_json`)
   — un solo POST con todo el `catalogs.json`. JUB crea los catálogos,
   sus ítems, aliases e hijos de forma recursiva.

3. **Enlaza cada catálogo al Observatory** con su nivel STORI (`level`):
   SPATIAL=0, TEMPORAL=1, INTEREST=2, REGULATORY=3.

Al terminar guarda los IDs generados por JUB en `.state.json` para que
los pasos siguientes los puedan leer sin repetir consultas.

**Salida:** Observatory + 4 catálogos creados en JUB. `.state.json` con los IDs.
**Sirve para:** establecer el esquema de clasificación antes de insertar datos.
**Conexión con el siguiente:** el paso 04 no depende del observatory directamente,
pero sí de que los catálogos existan para que los `interest_ids` de los records
sean resolubles por JUB.

---

### `04_datasource_y_records.py`
Registra los datos crudos en JUB en dos pasos:

1. **Registra el DataSource** — descriptor del CSV: nombre, formato y URI
   de conexión (`file://...`). No sube el archivo en sí, solo su metadata.

2. **Bulk-ingest de los 1048 DataRecords** (`ingest_records_from_json`)
   — un solo POST con todo el `data_records.json`. Cada record lleva:
   - `spatial_id` → municipio (ej. `MX_01_001`)
   - `temporal_id` → año (ej. `2004-01-01T00:00:00+00:00`)
   - `interest_ids` → sustancia y clasificación (ej. `["CAS_71-43-2", "IARC_1"]`)
   - `numerical_interest_ids` → mediciones (ej. `{"CANTIDAD_KG": 3.0}`)

3. **Muestra ejemplos de consulta DSL** — filtra records por dimensión
   usando `VS()` (espacial), `VT()` (temporal) y `VI()` (interés).

Al terminar agrega el `source_id` al `.state.json`.

**Salida:** DataSource + 1048 records en JUB. `.state.json` actualizado.
**Sirve para:** hacer los datos del CSV consultables y filtrables por el DSL.
**Conexión con el siguiente:** el paso 05 usa el `source_id` para ligar products
al datasource, y usa los catalog items para etiquetar los products.

---

### `05_products.py`
Crea los Products del Observatory — artefactos de datos con identidad
propia, etiquetados con CatalogItems para que sean buscables por dimensión.

Primero recupera los IDs internos de los CatalogItems (`list_catalog_items`)
y construye un índice `{value → catalog_item_id}` para poder referenciarlos
por nombre al crear los products.

Luego crea dos tipos de products:

1. **Product de entrada** (`prod-benceno-retc-dataset`) — representa el
   dataset completo, etiquetado con `MX` (México) y `BENCENO`. Sube el
   CSV original al product (`upload_product`).

2. **Products por año** (uno por cada año 2004-2014) — cada uno etiquetado
   con su CatalogItem temporal (`Y2004`, `Y2005`, …) y la sustancia.
   Permiten filtrar y descargar los datos de un año específico.

Todos los products se enlazan al Observatory con `link_product_to_observatory`.

**Salida:** 12 products en JUB (1 entrada + 11 por año), todos en el observatory.
**Sirve para:** que los datos sean navegables dentro del observatory por dimensión.
**Conexión con el siguiente:** el paso 06 lista y consulta todo lo creado.

---

### `06_consultas.py`
Recorre todo lo que se indexó y muestra cómo consultarlo:

1. **Listados generales** — observatories, catálogos, datasources y products.
2. **Detalle por ID** — observatory y datasource completos.
3. **Consultas DSL** — ejemplos de filtros encadenados:
   - `VI(BENCENO)` — todos los records de benceno
   - `VT(Y2004)` — records del año 2004
   - `VS(MX_01_001).VI(BENCENO)` — benceno en Aguascalientes
   - `VI(EXCEDE_NOM_EYT)` — registros que superan el umbral normativo
4. **Products del Observatory** — lista los products enlazados.
5. **Catálogos del Observatory** — lista los catálogos con su level STORI.

**Salida:** reporte completo en consola de todo lo indexado.
**Sirve para:** verificar que el flujo completo funcionó correctamente,
y como referencia de cómo consultar JUB desde código.

---

## Modelo de datos en JUB (STORI)

```
Observatory  obs_benceno_retc
│
├── Catalog  SPATIAL     México → Estado → Municipio  (level 0)
├── Catalog  TEMPORAL    Años 2004-2014               (level 1)
├── Catalog  INTEREST    Sustancias RETC (Benceno)    (level 2)
├── Catalog  REGULATORY  Umbrales NOM-EYT / NOM-MPU  (level 3)
│
├── DataSource  src_benceno_retc
│   └── DataRecord × 1048  (una fila del CSV por record)
│         spatial_id  → municipio
│         temporal_id → año
│         interest_ids → sustancia, clasificación IARC
│         numerical_interest_ids → cantidad, índices, umbrales
│
└── Products
    ├── prod-benceno-retc-dataset  (dataset completo + archivo CSV)
    ├── prod-benceno-retc-2004     (etiquetado Y2004 + BENCENO)
    ├── prod-benceno-retc-2005
    │   ...
    └── prod-benceno-retc-2014
```

---

## Cómo adaptar a tu propio CSV

1. Copia `preparacion_datos/02_generar_catalogos.py` y ajusta las funciones
   `build_X_catalog()` y `row_to_data_record()` a las columnas de tu CSV.
2. Ajusta las constantes `OBSERVATORY_ID`, `DATASOURCE` y los `product_id`
   en los pasos 03-05.
3. El resto del flujo (bulk upload, DSL queries, products) funciona igual
   para cualquier dataset.
