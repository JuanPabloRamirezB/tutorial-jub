"""
Paso 4.11 — Orbifaas: observatorios por año (WRS 202/034, Tier T1)

Por cada uno de los últimos MAX_YEARS años con escenas en RESULTS_DIR:
  1. Reutiliza o crea los catálogos:
       SPATIAL  → Entidades Federativas (existente): Michoacán [16] + Nacional
                  Orbifaas — Lago de Cuitzeo (nuevo): item lago-cuitzeo
       TEMPORAL → Orbifaas — Fechas (nuevo): un item por año + por fecha exacta
       INTEREST → Orbifaas — Productos derivados (nuevo): NDVI, NDWI, RGB, RGB_HIGH_CONTRAST
  2. Crea (o reutiliza) el Service "Orbifaas Processing Pipeline"
  3. Crea un observatory por año: obs_landsat8_202034_YYYY
       → con los 3 catálogos enlazados y el service vinculado
  4. Sube los primeros MAX_PRODUCTS productos del año al observatorio
       Cada producto se etiqueta con:
         SPATIAL  → Lago de Cuitzeo + Michoacán + México
         TEMPORAL → fecha exacta de adquisición de esa escena
         INTEREST → tipo detectado del nombre del archivo (NDVI/NDWI/RGB/RGB_HIGH_CONTRAST)

Filtros fijos: WRS 202034, Tier T1

Ejecutar:
    python prueba/paso_04_11_landsat8.py

Variables de entorno:
    JUB_API_URL    — default: http://localhost:5000
    JUB_USERNAME   — default: invitado
    JUB_PASSWORD   — default: invitado
    RESULTS_DIR    — default: /mnt/d/orbifaas_results/tasks_working_dir
    MAX_YEARS      — default: 3  (últimos N años con escenas)
    MAX_SCENES     — default: 3  (primeras M carpetas/escenas por año)
"""

import asyncio
import os
from pathlib import Path

from jub.client.v2 import JubClientBuilder
import jub.dto.v2 as DTO

# ── Configuración ─────────────────────────────────────────────────────────────

JUB_URL  = os.environ.get("JUB_API_URL",  "https://apix.tamps.cinvestav.mx/jub")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

RESULTS_DIR    = Path(os.environ.get("RESULTS_DIR", "/mnt/d/orbifaas_results/tasks_working_dir"))
MAX_YEARS      = int(os.environ.get("MAX_YEARS",   "3"))
MAX_SCENES     = int(os.environ.get("MAX_SCENES",  "3"))

WRS_FILTER         = "202034"
TIER_FILTER        = "T1"
IMAGE_EXTENSIONS   = {".png", ".jpg", ".tif", ".tiff"}
DATASOURCE_OBS_ID  = "obs_Orbifaas_202034_datasource"
DATASOURCE_PDF     = Path("/mnt/d/Landsat8Processing/OrbiFaaS_An_orbital_method_to_build_Continuum_Earth_Observation_Systems.pdf")

# ── Definición del Service / Workflow ─────────────────────────────────────────

SERVICE_NAME = "Orbifaas Processing Pipeline"

PIPELINE_STAGES = [
    {
        "stage"   : {"name": "Descompresión",             "source": "raw_tar_gz",      "sink": "raw_bands",        "endpoint": "/landsat8/uncompress"},
        "pattern" : {"name": "l8-uncompress-pattern",     "task": "uncompress",        "pattern": "pipeline",      "workers": 1},
        "block"   : {"name": "l8-uncompress",             "image": "ddomizzi/lz4:v1",  "command": "mkdir -p out_dir && tar -xf image.tar.gz -C out_dir", "description": "Descomprime escenas Orbifaas en formato tar.gz"},
    },
    {
        "stage"   : {"name": "Correcciones atmosféricas", "source": "raw_bands",       "sink": "corrected_bands",  "endpoint": "/landsat8/atmospheric"},
        "pattern" : {"name": "l8-atmospheric-pattern",    "task": "correct",           "pattern": "pipeline",      "workers": 1},
        "block"   : {"name": "l8-atmospheric",            "image": "ghcr.io/osgeo/gdal:ubuntu-full-latest", "command": "python /app/main.py /path/to/image image_name -o out_dir", "description": "Aplica correcciones atmosféricas a las bandas"},
    },
    {
        "stage"   : {"name": "Recorte (crop)",            "source": "corrected_bands", "sink": "cropped_bands",    "endpoint": "/landsat8/crop"},
        "pattern" : {"name": "l8-crop-pattern",           "task": "crop",              "pattern": "pipeline",      "workers": 1},
        "block"   : {"name": "l8-crop",                   "image": "ghcr.io/osgeo/gdal:ubuntu-full-latest", "command": "python /app/crop.py /path/to/image image_name lon1 lat1 lon2 lat2 -o out_dir", "description": "Recorta las bandas a la región de interés"},
    },
    {
        "stage"   : {"name": "Productos derivados",       "source": "cropped_bands",   "sink": "derived_products", "endpoint": "/landsat8/derivatives"},
        "pattern" : {"name": "l8-derivatives-pattern",    "task": "derive",            "pattern": "pipeline",      "workers": 1},
        "block"   : {"name": "l8-derivatives",            "image": "ghcr.io/osgeo/gdal:ubuntu-full-latest", "command": "python /app/main.py /path/to/image image_name -o out_dir", "description": "Genera índices NDVI y NDWI + composiciones RGB"},
    },
]

CATALOG_LEVELS = {"SPATIAL": 0, "TEMPORAL": 1, "INTEREST": 2, "REFERENCE": 3}

# Catálogo espacial existente en el servidor
ENTIDADES_CATALOG_ID = "ENTIDADES_FEDERATIVAS"
MICHOACAN_VALUE      = "16"       # item value en ENTIDADES_FEDERATIVAS
NACIONAL_VALUE       = "NACIONAL" # item value en ENTIDADES_FEDERATIVAS

# Catálogos nuevos a crear si no existen
CUITZEO_CATALOG_NAME = "Orbifaas — Lago de Cuitzeo"
CUITZEO_ITEM = {"catalog_item_id": "lago-cuitzeo", "name": "Lago de Cuitzeo", "value": "LAGO_CUITZEO", "code": 0, "value_type": "STRING"}

INTEREST_ITEMS = [
    {"catalog_item_id": "int-ndvi",   "name": "NDVI",               "value": "NDVI",              "code": 0, "value_type": "STRING"},
    {"catalog_item_id": "int-ndwi",   "name": "NDWI",               "value": "NDWI",              "code": 1, "value_type": "STRING"},
    {"catalog_item_id": "int-rgb",    "name": "RGB",                "value": "RGB",               "code": 2, "value_type": "STRING"},
    {"catalog_item_id": "int-rgb-hc", "name": "RGB Alto contraste", "value": "RGB_HIGH_CONTRAST", "code": 3, "value_type": "STRING"},
]

# Orden importa: RGB_HIGH_CONTRAST antes de RGB para evitar match parcial
INTEREST_KEYWORDS = ["RGB_HIGH_CONTRAST", "NDVI", "NDWI", "RGB"]


# ── Helpers ───────────────────────────────────────────────────────────────────

def is_conflict(err) -> bool:
    return any(k in str(err) for k in ("409", "403", "already", "duplicate", "exists", "Forbidden"))


def parse_scene_id(scene_id: str) -> dict:
    parts    = scene_id.split("_")
    path_row = parts[2]
    acq      = parts[3]
    return {
        "sensor"    : parts[0],
        "level"     : parts[1],
        "wrs_path"  : path_row[:3],
        "wrs_row"   : path_row[3:],
        "acq_date"  : f"{acq[:4]}-{acq[4:6]}-{acq[6:]}",
        "acq_year"  : acq[:4],
        "tier"      : parts[6] if len(parts) > 6 else "",
        "collection": parts[5] if len(parts) > 5 else "",
    }


def scan_scenes(results_dir: Path) -> list[str]:
    """Devuelve scene_ids LC08 WRS 202034 Tier T1, ordenados por fecha de adquisición."""
    return [
        d.name for d in sorted(results_dir.iterdir())
        if d.is_dir()
        and d.name.startswith("LC08_")
        and WRS_FILTER in d.name
        and d.name.endswith(f"_{TIER_FILTER}")
    ]


def group_by_year(scenes: list[str]) -> dict[str, list[str]]:
    by_year: dict[str, list[str]] = {}
    for s in scenes:
        year = parse_scene_id(s)["acq_year"]
        by_year.setdefault(year, []).append(s)
    return dict(sorted(by_year.items()))


def detect_interest(filename: str) -> str | None:
    upper = filename.upper()
    for kw in INTEREST_KEYWORDS:
        if kw in upper:
            return kw
    return None


def scan_products(scene_dir: Path) -> list[str]:
    if not scene_dir.is_dir():
        return []
    return [
        f.name for f in sorted(scene_dir.iterdir())
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    ]


# ── Catálogos ─────────────────────────────────────────────────────────────────

async def ensure_catalogs(
    jub,
    scenes_by_year: dict[str, list[str]],
) -> tuple[list[str], list[str], dict[str, str]]:
    """
    Reutiliza ENTIDADES_FEDERATIVAS (SPATIAL existente) y crea los catálogos faltantes.
    Devuelve (catalog_ids, catalog_types, item_index).
    item_index: {item_value → catalog_item_id}
    """
    unique_years = sorted(scenes_by_year.keys())
    unique_dates: dict[str, str] = {}
    for scenes in scenes_by_year.values():
        for s in scenes:
            date = parse_scene_id(s)["acq_date"]
            if date not in unique_dates:
                unique_dates[date] = f"{date}T00:00:00"

    year_items = [
        {
            "catalog_item_id": f"tmp-{y}",
            "name": y, "value": y, "code": i,
            "value_type": "STRING", "temporal_value": f"{y}-01-01T00:00:00",
        }
        for i, y in enumerate(unique_years)
    ]
    date_items = [
        {
            "catalog_item_id": f"tmp-{d}",
            "name": d, "value": d, "code": len(unique_years) + i,
            "value_type": "STRING", "temporal_value": iso,
        }
        for i, (d, iso) in enumerate(sorted(unique_dates.items()))
    ]

    # Catálogos a crear si no existen (los faltantes)
    new_catalogs_def = [
        {
            "name"         : CUITZEO_CATALOG_NAME,
            "value"        : "L8_CUITZEO",
            "catalog_type" : "SPATIAL",
            "items"        : [CUITZEO_ITEM],
        },
        {
            "name"         : "Orbifaas — Fechas",
            "value"        : "ORBIFAAS_FECHAS",
            "catalog_type" : "TEMPORAL",
            "items"        : year_items + date_items,
        },
        {
            "name"         : "Orbifaas — Productos derivados",
            "value"        : "ORBIFAAS_PRODUCTS",
            "catalog_type" : "INTEREST",
            "items"        : INTEREST_ITEMS,
        },
    ]

    existing: dict[str, str] = {}
    list_r = await jub.list_catalogs()
    if list_r.is_ok:
        for c in list_r.unwrap():
            existing[c.name] = c.catalog_id

    # Comenzar con ENTIDADES_FEDERATIVAS (existente)
    ent_r = await jub.get_catalog(ENTIDADES_CATALOG_ID)
    if ent_r.is_err:
        print(f"  ✗  ERROR cargando '{ENTIDADES_CATALOG_ID}': {ent_r.unwrap_err()}")
        return [], [], {}
    print(f"  ↩  [SPATIAL] 'Entidades Federativas'  id={ENTIDADES_CATALOG_ID}")

    catalog_ids:   list[str] = [ENTIDADES_CATALOG_ID]
    catalog_types: list[str] = ["SPATIAL"]

    for cat_def in new_catalogs_def:
        if cat_def["name"] in existing:
            cat_id = existing[cat_def["name"]]
            print(f"  ↩  [{cat_def['catalog_type']}] '{cat_def['name']}'  id={cat_id}")
        else:
            r = await jub.create_catalog_from_json(data=cat_def)
            if r.is_err:
                print(f"  ✗  ERROR creando '{cat_def['name']}': {r.unwrap_err()}")
                return [], [], {}
            cat_id = r.unwrap().catalog_id
            print(f"  ✓  [{cat_def['catalog_type']}] '{cat_def['name']}'  id={cat_id}")
        catalog_ids.append(cat_id)
        catalog_types.append(cat_def["catalog_type"])

    # Construir item_index de todos los catálogos
    item_index: dict[str, str] = {}
    for cat_id in catalog_ids:
        r = await jub.get_catalog(cat_id)
        if r.is_ok:
            for item in r.unwrap().items:
                item_index[item.value] = item.catalog_item_id

    print(f"  Items cargados: {len(item_index)}")
    return catalog_ids, catalog_types, item_index


# ── Service / Workflow ────────────────────────────────────────────────────────

async def ensure_service(jub) -> str | None:
    search_r = await jub.search_services(DTO.ServiceQueryDTO(
        query=f"jub.v1.SVC(name={SERVICE_NAME})", limit=1
    ))
    if search_r.is_ok and search_r.unwrap():
        svc = search_r.unwrap()[0]
        print(f"  ↩  Service ya existía: {svc.service_id}")
        return svc.service_id

    stages = [
        DTO.StageInlineDTO(
            name           = s["stage"]["name"],
            source         = s["stage"]["source"],
            sink           = s["stage"]["sink"],
            endpoint       = s["stage"]["endpoint"],
            transformation = DTO.PatternInlineDTO(
                name           = s["pattern"]["name"],
                task           = s["pattern"]["task"],
                pattern        = s["pattern"]["pattern"],
                workers        = s["pattern"]["workers"],
                building_block = DTO.BuildingBlockInlineDTO(
                    name        = s["block"]["name"],
                    image       = s["block"]["image"],
                    command     = s["block"]["command"],
                    description = s["block"]["description"],
                ),
            ),
        )
        for s in PIPELINE_STAGES
    ]

    r = await jub.index_service(DTO.ServiceIndexDTO(
        name        = SERVICE_NAME,
        owner_id    = jub.user_id,
        description = "Pipeline de procesamiento de escenas Orbifaas: descompresión, correcciones atmosféricas, recorte y generación de productos derivados (NDVI, NDWI, RGB).",
        public      = True,
        workflow    = DTO.WorkflowInlineDTO(name="Orbifaas Workflow", stages=stages),
    ))
    if r.is_err:
        print(f"  ✗  ERROR creando service: {r.unwrap_err()}")
        return None

    resp = r.unwrap()
    print(f"  ✓  Service creado  service_id={resp.service_id}")
    return resp.service_id


# ── Observatory ───────────────────────────────────────────────────────────────

async def ensure_observatory(
    jub,
    obs_id: str,
    title: str,
    description: str,
    obs_type: str = "sink",
    extra_meta: dict | None = None,
) -> str | None:
    meta = {"source": "Orbifaas", "wrs": "202/034", "type": obs_type, "DOI": "j.future.2025.107992"}
    if extra_meta:
        meta.update(extra_meta)

    r = await jub.setup_observatory(DTO.ObservatorySetupDTO(
        observatory_id = obs_id,
        title          = title,
        description    = description,
        image_url      = "https://significado.com/wp-content/uploads/tecnologia/Imagen-Satelital.jpg",
        metadata       = meta,
    ))
    if r.is_ok:
        task_id    = r.unwrap().task_id
        complete_r = await jub.complete_task(task_id, DTO.TaskCompleteDTO(success=True))
        status     = "activado" if complete_r.is_ok else f"error al activar: {complete_r.unwrap_err()}"
        print(f"  ✓  [{obs_type}] Observatory creado y {status}: {obs_id}")
        return obs_id
    if is_conflict(r.unwrap_err()):
        print(f"  ↩  [{obs_type}] Observatory ya existía: {obs_id}")
        return obs_id
    print(f"  ✗  ERROR: {r.unwrap_err()}")
    return None


async def link_catalogs(jub, obs_id: str, catalog_ids: list[str], catalog_types: list[str]):
    for cat_id, cat_type in zip(catalog_ids, catalog_types):
        level = CATALOG_LEVELS[cat_type]
        r = await jub.link_catalog_to_observatory(obs_id, DTO.LinkCatalogDTO(catalog_id=cat_id, level=level))
        if r.is_ok:
            print(f"    ✓  [{cat_type}] enlazado  level={level}")
        elif is_conflict(r.unwrap_err()):
            print(f"    ↩  [{cat_type}] ya enlazado")
        else:
            print(f"    ✗  ERROR enlace [{cat_type}]: {r.unwrap_err()}")


# ── Productos ─────────────────────────────────────────────────────────────────

async def upload_product_file(
    jub,
    obs_id: str,
    prod_path: Path,
    prod_name: str,
    tag_ids: list[str],
    existing: dict[str, str],
) -> str | None:
    """Crea un product, lo enlaza al observatory y sube el archivo. Devuelve product_id o None."""
    size_kb = prod_path.stat().st_size / 1024
    print(f"      {prod_name}  ({size_kb:.1f} KB)")

    create_r = await jub.create_product(DTO.ProductCreateDTO(
        name             = prod_name,
        description      = f"{prod_path.parent.name} — {prod_name}",
        observatory_id   = obs_id,
        catalog_item_ids = tag_ids,
    ))
    if create_r.is_err:
        print(f"        ✗  ERROR create_product: {create_r.unwrap_err()}")
        return None

    product_id          = create_r.unwrap().product_id
    existing[prod_name] = product_id
    print(f"        ✓  Creado  product_id={product_id}")

    link_r = await jub.link_product_to_observatory(obs_id, DTO.LinkProductDTO(product_id=product_id))
    if link_r.is_err and not is_conflict(link_r.unwrap_err()):
        print(f"        ✗  ERROR link: {link_r.unwrap_err()}")

    upload_r = await jub.upload_product(product_id, str(prod_path))
    if upload_r.is_err:
        print(f"        ✗  ERROR upload: {upload_r.unwrap_err()}")
        return None

    upload = upload_r.unwrap()
    print(f"        ✓  Subida  job_id={upload.job_id}  status={upload.status}")
    return product_id


# ── Datasource observatory ────────────────────────────────────────────────────

async def setup_datasource_observatory(
    jub,
    catalog_ids: list[str],
    catalog_types: list[str],
    item_index: dict[str, str],
    service_id: str | None,
) -> str | None:
    """Crea (o reutiliza) el observatory datasource con el PDF metodológico."""
    result = await ensure_observatory(
        jub, DATASOURCE_OBS_ID,
        title       = "Orbifaas 8 — Datasource WRS 202/034",
        description = "Datos de origen: escenas Orbifaas 8 WRS 202/034, Lago de Cuitzeo, Michoacán. Paper metodológico OrbiFaaS.",
        obs_type    = "datasource",
    )
    if result is None:
        return None

    await link_catalogs(jub, DATASOURCE_OBS_ID, catalog_ids, catalog_types)

    if service_id:
        r = await jub.link_service_to_observatory(DATASOURCE_OBS_ID, service_id)
        if r.is_ok:
            print(f"    ✓  Service enlazado")
        elif is_conflict(r.unwrap_err()):
            print(f"    ↩  Service ya enlazado")
        else:
            print(f"    ✗  ERROR enlace service: {r.unwrap_err()}")

    # Subir PDF
    spatial_ids = [item_index[v] for v in ("LAGO_CUITZEO", MICHOACAN_VALUE, NACIONAL_VALUE) if v in item_index]
    existing: dict[str, str] = {}
    obs_prods_r = await jub.list_observatory_products(DATASOURCE_OBS_ID)
    if obs_prods_r.is_ok:
        for p in obs_prods_r.unwrap():
            existing[p.name] = p.product_id

    pdf_name = DATASOURCE_PDF.name
    if not DATASOURCE_PDF.exists():
        print(f"    ⚠  PDF no encontrado: {DATASOURCE_PDF}")
    elif pdf_name in existing:
        print(f"    ↩  PDF ya existía: {pdf_name}")
    else:
        pid = await upload_product_file(
            jub, DATASOURCE_OBS_ID, DATASOURCE_PDF, pdf_name, spatial_ids, existing
        )
        if pid:
            print(f"    ✓  PDF subido: {pdf_name}")

    return DATASOURCE_OBS_ID


# ── Año ───────────────────────────────────────────────────────────────────────

async def process_year(
    jub,
    year: str,
    scenes: list[str],
    catalog_ids: list[str],
    catalog_types: list[str],
    item_index: dict[str, str],
    service_id: str | None,
    datasource_obs_id: str | None = None,
) -> dict:
    summary = {"created": 0, "uploaded": 0, "skipped": 0, "missing": 0, "err": 0}

    obs_id = f"obs_Orbifaas_202034_{year}"

    # ── Observatory ────────────────────────────────────────────────────────────
    ds_meta = {"datasource_observatory_id": datasource_obs_id} if datasource_obs_id else {}
    result = await ensure_observatory(
        jub, obs_id,
        title       = f"Orbifaas — Lago de Cuitzeo — {year}",
        description = f"Productos derivados Orbifaas | WRS 202/034 | Lago de Cuitzeo, Michoacán | Año {year}",
        obs_type    = "sink",
        extra_meta  = {"year": year},
    )
    if result is None:
        summary["err"] += 1
        return summary

    # ── Catálogos ──────────────────────────────────────────────────────────────
    await link_catalogs(jub, obs_id, catalog_ids, catalog_types)

    # ── Service ────────────────────────────────────────────────────────────────
    if service_id:
        r = await jub.link_service_to_observatory(obs_id, service_id)
        if r.is_ok:
            print(f"    ✓  Service enlazado")
        elif is_conflict(r.unwrap_err()):
            print(f"    ↩  Service ya enlazado")
        else:
            print(f"    ✗  ERROR enlace service: {r.unwrap_err()}")

    # Spatial tags compartidos por todos los productos del año
    spatial_ids = [
        item_index[v] for v in ("LAGO_CUITZEO", "MICHOACAN", "MEXICO")
        if v in item_index
    ]

    # ── Productos: primeros MAX_PRODUCTS del año ───────────────────────────────
    existing: dict[str, str] = {}
    obs_prods_r = await jub.list_observatory_products(obs_id)
    if obs_prods_r.is_ok:
        for p in obs_prods_r.unwrap():
            existing[p.name] = p.product_id

    scenes_added      = 0
    first_product_id: str | None = None

    for scene_id in scenes:
        if scenes_added >= MAX_SCENES:
            break

        info      = parse_scene_id(scene_id)
        date_tag  = item_index.get(info["acq_date"])
        scene_dir = RESULTS_DIR / scene_id
        prod_names = scan_products(scene_dir)

        print(f"\n    Escena {scene_id}  ({len(prod_names)} productos)")

        for prod_name in prod_names:
            prod_path = scene_dir / prod_name
            if not prod_path.exists():
                print(f"      ⚠  No encontrado: {prod_path}")
                summary["missing"] += 1
                continue

            if prod_name in existing:
                print(f"      {prod_name}  →  ya existía, omitido")
                summary["skipped"] += 1
                continue

            interest_value = detect_interest(prod_name)
            interest_tag   = item_index.get(interest_value) if interest_value else None
            if not interest_value:
                print(f"      ⚠  Sin interest detectado en: {prod_name}")

            tag_ids = spatial_ids + ([date_tag] if date_tag else []) + ([interest_tag] if interest_tag else [])

            pid = await upload_product_file(jub, obs_id, prod_path, prod_name, tag_ids, existing)
            if pid:
                if first_product_id is None:
                    first_product_id = pid
                summary["created"]  += 1
                summary["uploaded"] += 1
            else:
                summary["err"] += 1

        scenes_added += 1

    # ── Preview ────────────────────────────────────────────────────────────────
    if first_product_id:
        preview_url = f"{JUB_URL}/products/{first_product_id}/download"
        upd_r = await jub.update_observatory(obs_id, DTO.ObservatoryUpdateDTO(image_url=preview_url))
        if upd_r.is_ok:
            print(f"    ✓  Preview actualizado")
        else:
            print(f"    ⚠  No se pudo actualizar preview: {upd_r.unwrap_err()}")

    return summary


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if not RESULTS_DIR.is_dir():
        print(f"ERROR: RESULTS_DIR no existe: {RESULTS_DIR}")
        return

    all_scenes = scan_scenes(RESULTS_DIR)
    if not all_scenes:
        print(f"No se encontraron escenas LC08 WRS {WRS_FILTER} Tier {TIER_FILTER} en {RESULTS_DIR}")
        return

    by_year   = group_by_year(all_scenes)
    all_years = sorted(by_year.keys())
    years     = all_years[-MAX_YEARS:]
    selected  = {y: by_year[y] for y in years}

    print(f"Escenas LC08 WRS {WRS_FILTER} {TIER_FILTER} encontradas: {len(all_scenes)}")
    print(f"Años disponibles: {all_years}  |  procesando últimos {len(years)}: {years}")
    print(f"Máx. escenas/año:   {MAX_SCENES}")
    print(f"RESULTS_DIR: {RESULTS_DIR}")

    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    jub = r.unwrap()
    print(f"Conectado  user_id={jub.user_id}\n")

    # ── 1. Catálogos ──────────────────────────────────────────────────────────
    print(f"{'─'*60}")
    print("  Catálogos")
    print(f"{'─'*60}")
    catalog_ids, catalog_types, item_index = await ensure_catalogs(jub, selected)
    if not catalog_ids:
        return

    # ── 2. Service ────────────────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Service: {SERVICE_NAME}")
    print(f"{'─'*60}")
    service_id = await ensure_service(jub)

    # ── 3. Observatory datasource (único, con PDF) ────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Observatory datasource")
    print(f"{'─'*60}")
    datasource_obs_id = await setup_datasource_observatory(jub, catalog_ids, catalog_types, item_index, service_id)

    # ── 4. Observatorios sink por año ─────────────────────────────────────────
    totals = {"created": 0, "uploaded": 0, "skipped": 0, "missing": 0, "err": 0}

    for year in years:
        scenes = selected[year]
        print(f"\n{'─'*60}")
        print(f"  Año {year}  ({len(scenes)} escenas disponibles)")
        print(f"{'─'*60}")
        s = await process_year(jub, year, scenes, catalog_ids, catalog_types, item_index, service_id, datasource_obs_id)
        for k in totals:
            totals[k] += s[k]

    # ── 5. Resumen ────────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"RESUMEN  (datasource + {len(years)} años sink)")
    print(f"{'='*60}")
    print(f"  Products creados  : {totals['created']}")
    print(f"  Subidas exitosas  : {totals['uploaded']}")
    print(f"  Ya existían       : {totals['skipped']}")
    if totals["missing"]:
        print(f"  Archivos faltantes: {totals['missing']}")
    if totals["err"]:
        print(f"  Errores           : {totals['err']}")


if __name__ == "__main__":
    asyncio.run(main())
