# Tutorial JUB V2 — Indexación de datos desde CSV y API V2

Este tutorial utiliza datos reales de emisiones de benceno del RETC (Registro de Emisiones y Transferencia de Contaminantes) en México, 2004-2014, adaptados al modelo y arquitectura de la **API V2** de JUB mediante clientes asíncronos y peticiones REST estructuradas.

---

## Estructura del tutorial

```text
tutorial-jub/
├── preparacion_datos/                  ← Pasos 01-02: sin conexión a JUB
│   ├── 01_analizar_csv.py              ← Explorar cualquier CSV
│   ├── 02_generar_catalogos.py         ← Generar los JSON que JUB recibirá
│   ├── catalogs.json                   ← Generado por el paso 02
│   ├── data_records.json               ← Generado por el paso 02
│   └── emisiones_benceno.csv           ← Dataset de ejemplo
│
└── v2/                                 ← Capa de interacción con la API V2 de JUB
    ├── 00_conexion.py                  ← Verificar acceso a JUB y autenticación
    ├── 01_users_v2.py                  ← Gestión de usuarios en /api/v2/users
    ├── 02_crear_observatory_v2.py      ← Crear observatory + registrar catálogos en V2
    ├── 02_actualizar_observatory_v2.py ← Actualizar propiedades del observatory en V2
    ├── 02_lista_observatory_v2.py      ← Listar y auditar observatories V2
    ├── 03_lista_catalog_items_v2.py    ← Consultar y gestionar ítems de catálogos V2
    ├── 04_crear_datasources_v2.py      ← Registrar fuentes de datos V2
    ├── 04_lista_datasources_v2.py      ← Listar y auditar fuentes de datos V2
    ├── 05_crear_productos_v2.py        ← Registrar productos macro y segmentados por año V2
    ├── 05_actualizar_productos_v2.py   ← Actualizar metadatos de productos V2
    ├── 05_lista_productos_v2.py        ← Listar y auditar productos V2
    └── 06_search_v2.py                 ← Explorar registros indexados usando el DSL V2

```
## Orden de ejecución

Ejecutar desde `/mnt/d/jub-api/jub-client/`:

```bash
# 1. Preparación de datos (fuera de línea, no requiere JUB activo)
python tutorial-jub/preparacion_datos/01_analizar_csv.py
python tutorial-jub/preparacion_datos/02_generar_catalogos.py

# 2. Conectividad y Usuarios V2
python tutorial-jub/v2/00_conexion.py
python tutorial-jub/v2/01_users_v2.py

# 3. Infraestructura de Observatorios y Catálogos V2
python tutorial-jub/v2/02_crear_observatory_v2.py
python tutorial-jub/v2/02_actualizar_observatory_v2.py
python tutorial-jub/v2/02_lista_observatory_v2.py
python tutorial-jub/v2/03_lista_catalog_items_v2.py

# 4. Fuentes de Datos V2
python tutorial-jub/v2/04_crear_datasources_v2.py
python tutorial-jub/v2/04_lista_datasources_v2.py

# 5. Gestión de Productos V2
python tutorial-jub/v2/05_crear_productos_v2.py
python tutorial-jub/v2/05_actualizar_productos_v2.py
python tutorial-jub/v2/05_lista_productos_v2.py

# 6. Consultas y Búsqueda Final V2
python tutorial-jub/v2/06_search_v2.py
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

### `v2/01_users_v2.py`
Interactúa con el endpoint /api/v2/users para validar la identidad y los permisos del usuario actual en el ecosistema JUB V2.

1. **Acción:** Realiza una petición GET para obtener el perfil del usuario autenticado, verificando su ID, roles y el scope de acceso a los observatorios.

**Salida:** Información detallada del usuario, incluyendo permisos y configuración de acceso.
**Sirve para:** Confirmar que las credenciales tienen los privilegios necesarios para realizar operaciones de escritura y administración.
Conexión con el siguiente: Asegura que el usuario tiene autorización para crear el Observatory en el paso 02.


---

### `v2/02_crear_observatory_v2.py'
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

### `v2/02_lista_observatory_v2.py'
Realiza un barrido completo de los observatorios registrados bajo las credenciales del usuario.

1. **Acción:** Consulta el endpoint /api/v2/observatories para listar todos los observatorios activos, mostrando su ID, nombre y fecha de creación.

**Salida:** Un reporte detallado con todos los observatorios detectados.
**Sirve para:** Auditoría rápida para supervisar qué proyectos están activos en la instancia de JUB.
**Conexión con el siguiente:** Validar que el obs_benceno_retc esté presente antes de consultar sus catálogos en el paso 03.

---

### 'v2/03_lista_catalog_items_v2.py'
Consulta y recupera los ítems específicos de cada catálogo.

1. **Acción:** Itera sobre los catálogos registrados y realiza consultas GET para listar todos los catalog_items (ej. todos los municipios, todos los años).

**Salida:** Un listado completo de los ítems que conforman los catálogos, incluyendo sus identificadores únicos.
**Sirve para:** Obtener los IDs necesarios (ej. Y2004) para luego poder etiquetar productos en el paso 05.
**Conexión con el siguiente:** Provee los mapeos necesarios para que el paso 04 y 05 asocien datos a ítems existentes.

---

### 'v2/04_crear_datasources_v2.py'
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

### 'v2/04_lista_datasources_v2.py'
Permite auditar el estado y la cantidad de registros asociados a un DataSource.

1. **Acción:** Consulta /api/v2/datasources/{id} para verificar la metadata y cuenta los registros ingestados.

**Salida:** Reporte del estado del datasource y cantidad de registros encontrados.
**Sirve para:** Verificar que la ingesta masiva del paso 04 se completó exitosamente.
**Conexión con el siguiente:** Asegura que los datos están listos para ser presentados como "Productos" en el paso 05.

---

### 'v2/05_crear_productos_v2.py'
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
### 'v2/05_actualizar_productos_v2.py'
Gestiona cambios en los metadatos de los productos ya creados.

1. **Acción:** Ejecuta una petición PATCH al endpoint de productos para modificar descripciones, estados de visibilidad o etiquetas de un producto específico.

**Salida:** Confirmación de que los metadatos del producto han sido actualizados.
**Sirve para:** Mantener la información de los productos actualizada sin perder la relación con los datos originales.
**Conexión con el siguiente:** Asegura que la información mostrada en el paso 06 (consultas) sea correcta.

---

### 'v2/05_lista_productos_v2.py'
Auditoría general de todos los productos del observatorio.

1. **Acción:** Consulta /api/v2/products para listar todos los artefactos registrados.

**Salida:** Listado detallado de productos con sus IDs, etiquetas y fecha de creación.
**Sirve para:** Verificar que la estructura de productos (Macro + Anuales) se encuentra íntegra.
Conexión con el siguiente: Confirma que el sistema está listo para la fase final de consultas en el paso 06.

---


### `06_search_v2.py`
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