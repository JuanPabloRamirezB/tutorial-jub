"""
Paso 4.10 — OsteoCad: dos observatorios por paciente con 3 etiquetas + service pipeline

Para cada uno de los primeros MAX_PATIENTS pacientes del CSV:
  1. Crea (o reutiliza) las 3 etiquetas compartidas:
       SPATIAL  → México
       INTEREST → OsteoCad, Cáncer de hueso
  2. Crea (o reutiliza) el Service "OsteoCad Pipeline" con workflow de 3 etapas:
       Stage 1 — Anonimización DICOM
       Stage 2 — Conversión DICOM→PNG
       Stage 3 — Detección de masas
  3. Por cada paciente crea DOS observatorios enlazados por metadata:
       datasource  obs_osteocad_ds_<patient_id>
                   → imágenes de DATASOURCE_DIR/<patient_id>/  (todas las imágenes del directorio)
       sink        obs_osteocad_sink_<patient_id>
                   → imágenes de BASE_DIR filtradas por el CSV
  4. Enlaza los catálogos a ambos observatorios
  5. Por cada imagen correspondiente:
       - Crea Product
       - Enlaza al observatory
       - Sube el archivo

Relaciones en metadata de cada observatory:
    datasource.metadata["sink_observatory_id"]        = obs_osteocad_sink_<patient_id>
    datasource.metadata["service_id"]                 = <service_id del pipeline>
    sink.metadata["datasource_observatory_id"]        = obs_osteocad_ds_<patient_id>
    sink.metadata["service_id"]                       = <service_id del pipeline>

Ejecutar:
    python prueba/paso_04_10_osteocad_labels.py

Variables de entorno:
    JUB_API_URL      — default: http://localhost:5000
    JUB_USERNAME     — default: invitado
    JUB_PASSWORD     — default: invitado
    DATASOURCE_DIR   — default: /mnt/d/osteocad_sample/extracted_annotated_images
    BASE_DIR         — default: /mnt/d/osteocad_sample/images with labels
    CSV_FILE         — default: <BASE_DIR>/reporte_anotaciones.csv
    MAX_PATIENTS     — default: 3
"""

import asyncio
import csv
import os
from collections import defaultdict
from pathlib import Path

from jub.client.v2 import JubClientBuilder
import jub.dto.v2 as DTO

# ── Configuración ─────────────────────────────────────────────────────────────

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

DATASOURCE_DIR = Path(os.environ.get("DATASOURCE_DIR", "/mnt/d/osteocad_sample/extracted_annotated_images"))
BASE_DIR       = Path(os.environ.get("BASE_DIR",       "/mnt/d/osteocad_sample/images with labels"))
CSV_FILE       = Path(os.environ.get("CSV_FILE",       str(BASE_DIR / "reporte_anotaciones.csv")))
MAX_PATIENTS   = int(os.environ.get("MAX_PATIENTS",    "2"))

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".dcm"}

# ── Definición de catálogos ───────────────────────────────────────────────────

# Catálogo SPATIAL reutilizado del servidor (ya existe, no se crea)
SPATIAL_CATALOG_NAME = "Entidades Federativas"
SPATIAL_ITEM_VALUE   = "NACIONAL"

# Catálogos propios de OsteoCad (se crean si no existen)
CATALOGS = [
    {
        "name"         : "Etiquetas — OsteoCad",
        "value"        : "OSTEOCAD_TAGS",
        "catalog_type" : "INTEREST",
        "items"        : [
            {"name": "OsteoCad",        "value": "OSTEOCAD",    "code": 0, "value_type": "STRING"},
            {"name": "Cáncer de hueso", "value": "BONE_CANCER", "code": 1, "value_type": "STRING"},
        ],
    },
]

CATALOG_LEVELS = {"SPATIAL": 0, "TEMPORAL": 1, "INTEREST": 2, "REFERENCE": 3}

# ── Helpers ───────────────────────────────────────────────────────────────────

def is_conflict(err) -> bool:
    return any(k in str(err) for k in ("409", "403", "already", "duplicate", "exists", "Forbidden"))


def load_csv(path: Path) -> dict[str, list[str]]:
    by_patient: dict[str, list[str]] = defaultdict(list)
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            patient = row["Paciente/Zip"].strip()
            imagen  = row["Imagen"].strip()
            if patient and imagen:
                by_patient[patient].append(imagen)
    return dict(by_patient)


def scan_images(directory: Path) -> list[str]:
    """Devuelve los nombres de archivo de imágenes en el directorio (no recursivo)."""
    if not directory.is_dir():
        return []
    return [
        f.name for f in sorted(directory.iterdir())
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    ]


# ── Definición del Service / Workflow ────────────────────────────────────────

SERVICE_NAME = "OsteoCad Pipeline"

# Cada etapa define: nombre, source, sink, endpoint y el BuildingBlock placeholder
PIPELINE_STAGES = [
    {
        "stage"   : {"name": "Anonimización DICOM",   "source": "raw_dicom",        "sink": "anonymized", "endpoint": "/osteocad/anonymize"},
        "pattern" : {"name": "osteocad-anon-pattern",  "task": "anonymize",          "pattern": "pipeline",      "workers": 1},
        "block"   : {"name": "osteocad-anonymizer",    "image": "python:3.11-slim",  "command": "python anonymize.py",  "description": "Anonimiza metadatos DICOM del paciente"},
    },
    {
        "stage"   : {"name": "Conversión DICOM→PNG",  "source": "anonymized_dicom", "sink": "png_images",       "endpoint": "/osteocad/convert"},
        "pattern" : {"name": "osteocad-conv-pattern",  "task": "convert",            "pattern": "pipeline",      "workers": 1},
        "block"   : {"name": "osteocad-converter",     "image": "python:3.11-slim",  "command": "python convert.py",    "description": "Convierte slices DICOM a PNG"},
    },
    {
        "stage"   : {"name": "Detección de masas",    "source": "png_images",       "sink": "annotated_images", "endpoint": "/osteocad/detect"},
        "pattern" : {"name": "osteocad-det-pattern",   "task": "detect",             "pattern": "pipeline",    "workers": 1},
        "block"   : {"name": "osteocad-detector",      "image": "python:3.11-slim",  "command": "python detect.py",     "description": "Detecta masas óseas y genera anotaciones"},
    },
]

# ── Catálogos ─────────────────────────────────────────────────────────────────

async def ensure_catalogs(jub) -> tuple[list[str], list[str], dict[str, str]]:
    """
    Reutiliza ENTIDADES_FEDERATIVAS (SPATIAL, ya existe en el servidor) y crea los
    catálogos propios de OsteoCad si no existen.
    Devuelve (catalog_ids, catalog_types, item_index {value → catalog_item_id}).
    """
    item_index: dict[str, str] = {}
    catalog_ids:   list[str] = []
    catalog_types: list[str] = []

    # ── 1. Reutilizar catálogo SPATIAL existente (buscar por nombre) ──────────
    all_cats_r = await jub.list_catalogs()
    if all_cats_r.is_err:
        print(f"  ✗  ERROR listando catálogos: {all_cats_r.unwrap_err()}")
        return [], [], {}
    spatial_cat_id = next(
        (c.catalog_id for c in all_cats_r.unwrap() if c.name == SPATIAL_CATALOG_NAME), None
    )
    if not spatial_cat_id:
        print(f"  ✗  ERROR: catálogo '{SPATIAL_CATALOG_NAME}' no encontrado en el servidor")
        return [], [], {}
    spatial_r = await jub.get_catalog(spatial_cat_id)
    if spatial_r.is_err:
        print(f"  ✗  ERROR obteniendo catálogo: {spatial_r.unwrap_err()}")
        return [], [], {}
    spatial_cat = spatial_r.unwrap()
    print(f"  ↩  [SPATIAL] '{spatial_cat.name}'  id={spatial_cat_id}")
    for item in spatial_cat.items:
        if item.value == SPATIAL_ITEM_VALUE:
            item_index[item.value] = item.catalog_item_id
            print(f"       item reutilizado: {item.value} → {item.catalog_item_id}")
            break
    if SPATIAL_ITEM_VALUE not in item_index:
        print(f"  ✗  ERROR: item '{SPATIAL_ITEM_VALUE}' no encontrado en '{SPATIAL_CATALOG_NAME}'")
        return [], [], {}
    catalog_ids.append(spatial_cat_id)
    catalog_types.append("SPATIAL")

    # ── 2. Crear catálogos propios de OsteoCad si no existen ─────────────────
    existing: dict[str, str] = {}
    list_r = await jub.list_catalogs()
    if list_r.is_ok:
        for c in list_r.unwrap():
            existing[c.name] = c.catalog_id

    for cat_def in CATALOGS:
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

        r = await jub.get_catalog(cat_id)
        if r.is_ok:
            for item in r.unwrap().items:
                item_index[item.value] = item.catalog_item_id

    print(f"  Items disponibles: {list(item_index.keys())}")
    return catalog_ids, catalog_types, item_index


# ── Service / Workflow ────────────────────────────────────────────────────────

async def ensure_service(jub) -> str | None:
    """Crea el Service 'OsteoCad Pipeline' si no existe. Devuelve el service_id."""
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
                name            = s["pattern"]["name"],
                task            = s["pattern"]["task"],
                pattern         = s["pattern"]["pattern"],
                workers         = s["pattern"]["workers"],
                building_block  = DTO.BuildingBlockInlineDTO(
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
        description = "Pipeline de procesamiento OsteoCad: anonimización, conversión DICOM→PNG y detección de masas óseas.",
        public      = True,
        workflow    = DTO.WorkflowInlineDTO(name="OsteoCad Workflow", stages=stages),
    ))
    if r.is_err:
        print(f"  ✗  ERROR creando service: {r.unwrap_err()}")
        return None

    resp = r.unwrap()
    print(f"  ✓  Service creado  service_id={resp.service_id}")
    print(f"     workflow_id={resp.workflow_id}  stages={resp.stage_ids}")
    return resp.service_id


# ── Observatory ───────────────────────────────────────────────────────────────

async def ensure_observatory(
    jub,
    obs_id: str,
    title: str,
    description: str,
    obs_type: str,
    extra_meta: dict[str, str] | None = None,
) -> str | None:
    meta = {"patient_id": obs_id.split("_")[-1], "source": "osteocad", "type": obs_type, "DOI":"j.infsof.2025.107911"}
    if extra_meta:
        meta.update(extra_meta)

    r = await jub.setup_observatory(DTO.ObservatorySetupDTO(
        observatory_id = obs_id,
        title          = title,
        description    = description,
        image_url      = "https://www.clikisalud.net/wp-content/uploads/2023/01/cancer-oseo.jpg",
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


# ── Imágenes ──────────────────────────────────────────────────────────────────

async def upload_images(
    jub,
    obs_id: str,
    base_dir: Path,
    patient_id: str,
    image_names: list[str],
    tag_ids: list[str],
    obs_label: str,
) -> dict:
    summary = {"created": 0, "uploaded": 0, "skipped": 0, "missing": 0, "err": 0}

    existing: dict[str, str] = {}
    obs_prods_r = await jub.list_observatory_products(obs_id)
    if obs_prods_r.is_ok:
        for p in obs_prods_r.unwrap():
            existing[p.name] = p.product_id

    first_product_id: str | None = None

    for img_name in image_names:
        img_path = base_dir / patient_id / img_name

        if not img_path.exists():
            print(f"      ⚠  No encontrada: {img_path}")
            summary["missing"] += 1
            continue

        size_kb = img_path.stat().st_size / 1024
        print(f"      {img_name}  ({size_kb:.1f} KB)")

        if img_name in existing:
            product_id = existing[img_name]
            print(f"        ℹ  Ya existe  product_id={product_id}")
            summary["skipped"] += 1
        else:
            create_r = await jub.create_product(DTO.ProductCreateDTO(
                name             = img_name,
                description      = f"{patient_id} — {img_name}",
                observatory_id   = obs_id,
                catalog_item_ids = tag_ids,
                metadata         = {"patient_id": patient_id, "source": "osteocad", "obs_type": obs_label},
            ))
            if create_r.is_err:
                print(f"        ✗ ERROR create_product: {create_r.unwrap_err()}")
                summary["err"] += 1
                continue
            product_id = create_r.unwrap().product_id
            existing[img_name] = product_id
            print(f"        ✓ Creado  product_id={product_id}")
            summary["created"] += 1

        link_r = await jub.link_product_to_observatory(obs_id, DTO.LinkProductDTO(product_id=product_id))
        if link_r.is_err and not is_conflict(link_r.unwrap_err()):
            print(f"        ✗ ERROR link: {link_r.unwrap_err()}")

        upload_r = await jub.upload_product(product_id, str(img_path))
        if upload_r.is_err:
            print(f"        ✗ ERROR upload: {upload_r.unwrap_err()}")
            summary["err"] += 1
            continue

        upload = upload_r.unwrap()
        print(f"        ✓ Subida  job_id={upload.job_id}  status={upload.status}")
        summary["uploaded"] += 1

        if first_product_id is None:
            first_product_id = product_id

    if first_product_id:
        preview_url = f"{JUB_URL}/products/{first_product_id}/download"
        upd_r = await jub.update_observatory(obs_id, DTO.ObservatoryUpdateDTO(image_url=preview_url))
        if upd_r.is_ok:
            print(f"    ✓  Preview actualizado")
        else:
            print(f"    ⚠  No se pudo actualizar preview: {upd_r.unwrap_err()}")

    return summary


async def process_patient(
    jub,
    patient_id: str,
    csv_images: list[str],
    catalog_ids: list[str],
    catalog_types: list[str],
    item_index: dict[str, str],
    service_id: str | None = None,
) -> dict:
    totals = {"created": 0, "uploaded": 0, "skipped": 0, "missing": 0, "err": 0}

    ds_obs_id   = f"obs_osteocad_ds_{patient_id}"
    sink_obs_id = f"obs_osteocad_sink_{patient_id}"

    svc_meta = {"service": SERVICE_NAME} if service_id else {}

    # ── Crear ambos observatorios con referencias cruzadas en metadata ─────────
    ds_obs_id = await ensure_observatory(
        jub, ds_obs_id,
        title       = f"OsteoCad DS — {patient_id}",
        description = f"Imágenes de TC extraídas (anotadas) — {patient_id}",
        obs_type    = "datasource",
        extra_meta  = {"sink_observatory_id": sink_obs_id, **svc_meta},
    )
    sink_obs_id = await ensure_observatory(
        jub, sink_obs_id,
        title       = f"OsteoCad Sink — {patient_id}",
        description = f"Imágenes de TC con etiquetas seleccionadas del CSV — {patient_id}",
        obs_type    = "sink",
        extra_meta  = {"datasource_observatory_id": ds_obs_id, **svc_meta},
    )

    if ds_obs_id is None or sink_obs_id is None:
        n = len(csv_images)
        totals["err"] += n
        return totals

    # ── Enlazar catálogos a ambos ──────────────────────────────────────────────
    print(f"  Catálogos → datasource")
    await link_catalogs(jub, ds_obs_id, catalog_ids, catalog_types)
    print(f"  Catálogos → sink")
    await link_catalogs(jub, sink_obs_id, catalog_ids, catalog_types)

    tag_ids = list(item_index.values())

    # ── Subir al observatory datasource: todas las imágenes del directorio ─────
    ds_images = scan_images(DATASOURCE_DIR / patient_id)
    print(f"\n  [datasource]  {ds_obs_id}  ({len(ds_images)} imágenes en disco)")
    s = await upload_images(jub, ds_obs_id, DATASOURCE_DIR, patient_id, ds_images, tag_ids, "datasource")
    for k in totals:
        totals[k] += s[k]

    # ── Subir al observatory sink: imágenes filtradas por el CSV ──────────────
    print(f"\n  [sink]  {sink_obs_id}  ({len(csv_images)} imágenes del CSV)")
    s = await upload_images(jub, sink_obs_id, BASE_DIR, patient_id, csv_images, tag_ids, "sink")
    for k in totals:
        totals[k] += s[k]

    return totals


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if not CSV_FILE.exists():
        print(f"ERROR: CSV no encontrado: {CSV_FILE}")
        return
    if not BASE_DIR.is_dir():
        print(f"ERROR: BASE_DIR no existe: {BASE_DIR}")
        return
    if not DATASOURCE_DIR.is_dir():
        print(f"ERROR: DATASOURCE_DIR no existe: {DATASOURCE_DIR}")
        return

    by_patient   = load_csv(CSV_FILE)
    all_patients = sorted(by_patient.keys())
    patients     = all_patients[:MAX_PATIENTS]
    total_imgs   = sum(len(by_patient[p]) for p in patients)

    print(f"CSV: {len(all_patients)} pacientes totales  |  procesando {len(patients)}  ({total_imgs} imágenes en CSV)")
    print(f"datasource: {DATASOURCE_DIR}")
    print(f"sink:       {BASE_DIR}")

    r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if r.is_err:
        print(f"ERROR auth: {r.unwrap_err()}")
        return
    jub = r.unwrap()
    print(f"Conectado  user_id={jub.user_id}\n")

    # ── 1. Catálogos ──────────────────────────────────────────────────────────
    print(f"{'─'*60}")
    print("  Catálogos compartidos")
    print(f"{'─'*60}")
    catalog_ids, catalog_types, item_index = await ensure_catalogs(jub)
    if not catalog_ids:
        return

    # ── 2. Service / Workflow ─────────────────────────────────────────────────
    print(f"\n{'─'*60}")
    print(f"  Service: {SERVICE_NAME}")
    print(f"{'─'*60}")
    service_id = await ensure_service(jub)

    # ── 3. Pacientes ──────────────────────────────────────────────────────────
    totals = {"created": 0, "uploaded": 0, "skipped": 0, "missing": 0, "err": 0}

    for patient_id in patients:
        csv_images = by_patient[patient_id]
        print(f"\n{'─'*60}")
        print(f"  {patient_id}")
        print(f"{'─'*60}")
        s = await process_patient(jub, patient_id, csv_images, catalog_ids, catalog_types, item_index, service_id)
        for k in totals:
            totals[k] += s[k]

    # ── 4. Resumen ────────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"RESUMEN  ({len(patients)} pacientes, 2 observatorios c/u)")
    if service_id:
        print(f"  Service: {service_id}")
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
