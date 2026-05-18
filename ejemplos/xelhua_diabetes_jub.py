"""
Xelhua + JUB — Flujo de diabetes (Dataset2.csv)

Pasos en orden:
  1. Conectar a JUB (online v0.1.0a4) y Xelhua (remoto)
  2. Crear catálogos en JUB:
       SPATIAL   → reutiliza "Entidades Federativas" (item NACIONAL)
       INTEREST  → "Dataset2 — Variables" (una item por columna del CSV)
  3. Crear/reutilizar Observatory "obs_xelhua_diabetes" y enlazar catálogos
  4. Registrar DataSource del CSV de origen
  5. Ingestar DataRecords (una fila del CSV = un record)
  6. Recuperar la solución de Xelhua por token y extraer DAG
  7. Indexar la solución como Service en JUB (Workflow con un Stage por BB)
  8. Enlazar Service → Observatory  (feature de v0.1.0a4)
  9. Ejecutar la solución completa en Xelhua y descargar resultados
 10. Crear Products de resultado en JUB y subir archivos

Ejecutar:
    python prueba/xelhua_diabetes_jub.py

Variables de entorno:
    JUB_API_URL       — default: https://apix.tamps.cinvestav.mx/jub
    JUB_USERNAME      — default: invitado
    JUB_PASSWORD      — default: invitado
    XEL_URL           — default: http://148.247.204.226:25000
    XEL_USER          — default: Guest
    XEL_PASS          — default: GuestP@ssword123
    SOLUTION_TOKEN    — token de la solución en Xelhua
    DATASET           — nombre del CSV en el workspace (default: Dataset2.csv)
    WORKSPACE         — workspace de Xelhua (default: Examples)
    DRY_RUN           — "true" para omitir ejecución Xelhua y uploads (default: false)
"""

import asyncio
import csv
import glob
import json
import os
import time
import zipfile
from datetime import datetime

from jub.client.v2 import JubClientBuilder
import jub.dto.v2 as DTO
import jub.enums as ENUM
from xelhua import Xelhua
from xelhua.dag import DAG, Service as XelService
from xelhua.exceptions import XelhuaError, TimeoutError as XelTimeoutError

# ── Configuración ─────────────────────────────────────────────────────────────

JUB_URL  = os.environ.get("JUB_API_URL",  "https://apix.tamps.cinvestav.mx/jub")
# JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")

XEL_URL  = os.environ.get("XEL_URL",  "http://148.247.204.198:25000")
XEL_USER = os.environ.get("XEL_USER", "Guest")
XEL_PASS = os.environ.get("XEL_PASS", "GuestP@ssword123")

SOLUTION_TOKEN = os.environ.get(
    "SOLUTION_TOKEN",
    "03332e974e43163bbfb19b70a7ef1fd9eb907cdee0094c1065c49da1c860b8ca",
)
DATASET   = os.environ.get("DATASET",   "Dataset2.csv")
WORKSPACE = os.environ.get("WORKSPACE", "Examples")
DRY_RUN   = os.environ.get("DRY_RUN",  "false").lower() == "true"

OBSERVATORY_ID = "obs_xelhua_diabetes"
RESOURCES_JSON = "/mnt/d/Xelhua/Xelhua/resources.json"
DATASET_PATH   = (
    "/mnt/d/Xelhua/Xelhua/localdata/LAKE/USERS"
    "/e792e731eda5f5651a3b371ec17a384f6b42e5c43389d4f69771ee4096e3505e"
    f"/Examples/{DATASET}"
)
TMP_DIR      = "/mnt/d/jub-api/jub-client/prueba/tmp/xelhua_diabetes_jub"

BB_BOOT_WAIT  = 45     # segundos de espera para boot de contenedores
RUN_TIMEOUT   = 300    # timeout de ejecución (segundos)
INGEST_BATCH  = 200    # filas por lote en ingest_records

SPATIAL_CATALOG_NAME  = "Entidades Federativas"
SPATIAL_ITEM_VALUE    = "NACIONAL"
INTEREST_CATALOG_NAME = "Dataset2 — Variables"

# Columnas categóricas → interest_ids (presencia booleana)
# Resto → numerical_interest_ids (valor numérico)
CATEGORICAL_COLS = {"GENDER", "ETHNIC", "DIAGNOSED", "CYCLE"}
SKIP_COLS        = {"NSEQN"}  # se usa como record_id, no como variable

# ── Helpers ───────────────────────────────────────────────────────────────────

def is_conflict(err) -> bool:
    return any(k in str(err) for k in ("409", "403", "already", "duplicate", "exists", "Forbidden"))


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


def slugify(text: str) -> str:
    return text.lower().replace(" ", "-").replace("/", "-").replace("_", "-")[:50]


def load_bb_images() -> dict[str, str]:
    if not os.path.exists(RESOURCES_JSON):
        return {}
    with open(RESOURCES_JSON) as f:
        data = json.load(f)
    return {name: info.get("image", "unknown") for name, info in data.get("resources", {}).items()}


def save_json(filename: str, data) -> str:
    """Guarda data como JSON en el directorio de trabajo actual. Devuelve la ruta."""
    path = os.path.join(os.getcwd(), filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"   Guardado: {path}")
    return path


# ── 2. Catálogos ──────────────────────────────────────────────────────────────

async def ensure_catalogs(
    jub, columns: list[str]
) -> tuple[str | None, str | None, str | None, dict[str, str]]:
    """
    Reutiliza ENTIDADES_FEDERATIVAS (SPATIAL) y crea Dataset2-Variables (INTEREST).
    Devuelve (spatial_cat_id, interest_cat_id, nacional_item_id, item_index).
    item_index: {col_name → catalog_item_id}
    """
    item_index: dict[str, str] = {}

    all_cats_r = await jub.list_catalogs()
    if all_cats_r.is_err:
        print(f"  ✗  ERROR listando catálogos: {all_cats_r.unwrap_err()}")
        return None, None, None, {}

    cat_map = {c.name: c.catalog_id for c in all_cats_r.unwrap()}

    # ── SPATIAL: reutilizar Entidades Federativas ─────────────────────────────
    spatial_cat_id   = cat_map.get(SPATIAL_CATALOG_NAME)
    nacional_item_id = None

    if spatial_cat_id:
        sp_r = await jub.get_catalog(spatial_cat_id)
        if sp_r.is_ok:
            for item in sp_r.unwrap().items:
                if item.value == SPATIAL_ITEM_VALUE:
                    nacional_item_id = item.value
                    print(f"  ↩  [SPATIAL] '{SPATIAL_CATALOG_NAME}' → NACIONAL = {nacional_item_id}")
                    break
    if not nacional_item_id:
        print(f"   No se encontró '{SPATIAL_CATALOG_NAME}/{SPATIAL_ITEM_VALUE}' en el servidor")

    # ── INTEREST: Dataset2 — Variables ────────────────────────────────────────
    interest_cat_id = cat_map.get(INTEREST_CATALOG_NAME)

    if interest_cat_id:
        print(f"  ↩  [INTEREST] '{INTEREST_CATALOG_NAME}'  id={interest_cat_id}")
        cat_r = await jub.get_catalog(interest_cat_id)
        if cat_r.is_ok:
            cat_items = cat_r.unwrap().items
            for item in cat_items:
                item_index[item.value] = item.value
            save_json("catalogs_dataset2.json", {
                "name":         INTEREST_CATALOG_NAME,
                "catalog_id":   interest_cat_id,
                "catalog_type": "INTEREST",
                "items": [
                    {"catalog_item_id": item.catalog_item_id, "name": item.name, "value": item.value}
                    for item in cat_items
                ],
            })
    elif columns:
        items_def = [
            {"catalog_item_id": f"col-{col.lower()}", "name": col, "value": col, "code": i, "value_type": "STRING"}
            for i, col in enumerate(columns)
        ]
        save_json("catalogs_dataset2.json", {
            "name":         INTEREST_CATALOG_NAME,
            "value":        "DATASET2_VARS",
            "catalog_type": "INTEREST",
            "items":        items_def,
        })
        r = await jub.create_catalog_from_json(data={
            "name":         INTEREST_CATALOG_NAME,
            "value":        "DATASET2_VARS",
            "catalog_type": "INTEREST",
            "items":        items_def,
        })
        if r.is_err:
            print(f"  ✗  ERROR creando catálogo de variables: {r.unwrap_err()}")
        else:
            interest_cat_id = r.unwrap().catalog_id
            print(f"  ✓  [INTEREST] '{INTEREST_CATALOG_NAME}'  id={interest_cat_id}")
            cat_r = await jub.get_catalog(interest_cat_id)
            if cat_r.is_ok:
                for item in cat_r.unwrap().items:
                    item_index[item.value] = item.value
    else:
        print(f"   Sin columnas disponibles — catálogo INTEREST no creado")

    print(f"  Variables en item_index: {len(item_index)}")
    return spatial_cat_id, interest_cat_id, nacional_item_id, item_index


# ── 3. Observatory ────────────────────────────────────────────────────────────

async def ensure_observatory(jub, spatial_cat_id: str | None, interest_cat_id: str | None) -> bool:
    r = await jub.setup_observatory(DTO.ObservatorySetupDTO(
        observatory_id = OBSERVATORY_ID,
        title          = "Xelhua — Flujo de Diabetes",
        description    = (
            "Resultados del flujo de diabetes ejecutado en Xelhua. "
            "Incluye estadísticas descriptivas y gráficas de variables clínicas."
        ),
        image_url      = "https://www.arkanalabs.com/wp-content/uploads/2021/10/diabetes.png",
        metadata       = {
            "Owner":         "Xelhua",
            "type":           "sink",
            "solution_token": SOLUTION_TOKEN[:16],
        },
    ))

    if r.is_ok:
        task_id = r.unwrap().task_id
        cr = await jub.complete_task(task_id, DTO.TaskCompleteDTO(success=True))
        print(f"  ✓  Observatory creado y activado: {OBSERVATORY_ID}")
    elif is_conflict(r.unwrap_err()):
        print(f"  ↩  Observatory ya existía: {OBSERVATORY_ID}")
    else:
        print(f"  ✗  ERROR: {r.unwrap_err()}")
        return False

    for cat_id, cat_type, level in [
        (spatial_cat_id,  "SPATIAL",  0),
        (interest_cat_id, "INTEREST", 2),
    ]:
        if not cat_id:
            continue
        lr = await jub.link_catalog_to_observatory(
            OBSERVATORY_ID, DTO.LinkCatalogDTO(catalog_id=cat_id, level=level)
        )
        if lr.is_ok:
            print(f"    ✓  [{cat_type}] enlazado  level={level}")
        elif is_conflict(lr.unwrap_err()):
            print(f"    ↩  [{cat_type}] ya enlazado")
        else:
            print(f"    ✗  [{cat_type}] ERROR: {lr.unwrap_err()}")

    return True


# ── 4. DataSource ─────────────────────────────────────────────────────────────

async def ensure_datasource(jub) -> str | None:
    ws_slug   = slugify(WORKSPACE)
    file_slug = slugify(DATASET.rsplit(".", 1)[0])
    ds_name   = f"xel-Diabetes-{file_slug}"

    r = await jub.register_data_source(DTO.DataSourceCreateDTO(
        name           = ds_name,
        description    = f"Dataset de entrada Xelhua: {WORKSPACE}/{DATASET}",
        format         = "csv",
        connection_uri = f"xelhua://{WORKSPACE}/{DATASET}",
    ))
    if r.is_ok:
        src_id = r.unwrap().source_id
        print(f"  ✓  DataSource '{ds_name}'  source_id={src_id}")
        return src_id
    if is_conflict(r.unwrap_err()):
        print(f"  ↩  DataSource ya existía — buscando source_id...")
        list_r = await jub.list_data_sources()
        if list_r.is_ok:
            for ds in list_r.unwrap():
                if ds.name == ds_name:
                    print(f"     source_id={ds.source_id}")
                    return ds.source_id
    print(f"  ✗  ERROR DataSource: {r.unwrap_err()}")
    return None


# ── 5. DataRecords ────────────────────────────────────────────────────────────

async def ingest_csv_records(
    jub,
    source_id: str,
    nacional_item_id: str,
    item_index: dict[str, str],
) -> int:
    if not os.path.exists(DATASET_PATH):
        print(f"   CSV no encontrado en disco: {DATASET_PATH}")
        return 0

    # Construir records
    records: list[DTO.DataRecordCreateDTO] = []
    with open(DATASET_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            nseqn      = row.get("NSEQN", str(len(records)))
            record_id  = f"diabetes-{nseqn}"

            interest_ids    = []
            numerical_ids   = {}
            raw_payload     = {"NSEQN": nseqn}

            for col, val in row.items():
                if col in SKIP_COLS or col not in item_index:
                    raw_payload[col] = val
                    continue
                try:
                    num = float(val)
                    if col in CATEGORICAL_COLS:
                        interest_ids.append(item_index[col])
                        raw_payload[col] = val
                    else:
                        numerical_ids[item_index[col]] = num
                except (ValueError, TypeError):
                    raw_payload[col] = val

            records.append(DTO.DataRecordCreateDTO(
                record_id               = record_id,
                spatial_id              = nacional_item_id,
                temporal_id             = "2024-01-01T00:00:00",
                interest_ids            = interest_ids,
                numerical_interest_ids  = numerical_ids,
                raw_payload             = raw_payload,
            ))

    total = len(records)
    save_json("datarecords_dataset2.json", [r.model_dump() for r in records])
    print(f"  CSV: {total} filas — ingiriendo en lotes de {INGEST_BATCH}...")

    ingested = 0
    for i in range(0, total, INGEST_BATCH):
        batch = records[i : i + INGEST_BATCH]
        r = await jub.ingest_records(source_id, batch)
        if r.is_ok:
            ingested += len(batch)
            print(f"    ✓ Lote {i // INGEST_BATCH + 1}/{-(-total // INGEST_BATCH)}: "
                  f"{len(batch)} records  (acum={ingested})")
        else:
            print(f"    ✗ ERROR lote {i // INGEST_BATCH + 1}: {r.unwrap_err()}")

    return ingested


# ── 6. Recuperar DAG de Xelhua ────────────────────────────────────────────────

def _clean_node(node: dict) -> dict:
    """Convierte un nodo de formato GUI al formato SDK."""
    service  = node.get("service") or node.get("name", "")
    params_r = node.get("params", {})
    if isinstance(params_r, dict):
        raw_action = params_r.pop("actions", "")
    else:
        raw_action = ""
    if isinstance(raw_action, list):
        action = raw_action[0] if raw_action else "REQUEST"
    else:
        action = raw_action or "REQUEST"
    result = {
        "id":       node["id"],
        "alias":    node.get("alias", ""),
        "service":  service,
        "children": [_clean_node(c) for c in node.get("children", [])],
        "actions":  [action],
        "params":   {action: params_r},
    }
    if "pattern" in node:
        result["pattern"] = node["pattern"]
    return result


def normalize_dag(dag_raw) -> list:
    if isinstance(dag_raw, list):
        return dag_raw
    if isinstance(dag_raw, dict):
        if dag_raw.get("service_type") == "DATASOURCE":
            return [_clean_node(c) for c in dag_raw.get("children", [])]
        return [_clean_node(dag_raw)]
    return []


def _collect_xel_services(nodes: list) -> list:
    result = []
    for node in nodes:
        action = node["actions"][0] if node.get("actions") else "REQUEST"
        params = node.get("params", {}).get(action, {})
        result.append(XelService(
            id      = node["id"],
            service = node["service"],
            action  = action,
            alias   = node.get("alias", ""),
            params  = params,
        ))
        result.extend(_collect_xel_services(node.get("children", [])))
    return result


def flatten_for_jub(tree: list) -> list[dict]:
    """Aplana el árbol de nodos para crear Stages en JUB."""
    from collections import deque
    nodes = []
    queue = deque([(n, None) for n in tree])
    while queue:
        node, parent_id = queue.popleft()
        action = node["actions"][0] if node.get("actions") else "REQUEST"
        nodes.append({
            "node_id":   node["id"],
            "bb_name":   node["service"],
            "action":    action,
            "parent_id": parent_id,
        })
        for child in node.get("children", []):
            queue.append((child, node["id"]))
    return nodes


# ── 7. Indexar Service en JUB ─────────────────────────────────────────────────

async def ensure_service(
    jub, sol_name: str, dag_nodes: list[dict], bb_images: dict
) -> str | None:
    slug = slugify(sol_name)
    svc_name = f"xel-sol-{slug}"

    # ¿Ya existe?
    search_r = await jub.search_services(DTO.ServiceQueryDTO(
        query=f"jub.v1.SVC(name={svc_name})", limit=1
    ))
    if search_r.is_ok and search_r.unwrap():
        svc = search_r.unwrap()[0]
        print(f"  ↩  Service ya existía: {svc.service_id}")
        return svc.service_id

    stages = []
    for node in dag_nodes:
        bb_name   = node["bb_name"]
        action    = node["action"]
        parent_id = node["parent_id"]
        source    = f"xelhua://{parent_id}/output" if parent_id else "xelhua://datasource/output"
        stages.append(DTO.StageInlineDTO(
            name     = f"{bb_name} — {action}",
            source   = source,
            sink     = f"xelhua://{node['node_id']}/output",
            endpoint = f"{XEL_URL}/executeDAG",
            transformation = DTO.PatternInlineDTO(
                name    = f"{bb_name}-{action}",
                task    = action,
                pattern = "xelhua-bb",
                workers = 1,
                building_block = DTO.BuildingBlockInlineDTO(
                    name        = f"xel-bb-{bb_name}",
                    command     = "python S.py",
                    image       = bb_images.get(bb_name, "unknown"),
                    description = f"Building Block Xelhua: {bb_name}",
                ),
            ),
        ))

    print(f"  Stages ({len(stages)}): {[n['bb_name'] + '/' + n['action'] for n in dag_nodes]}")

    r = await jub.index_service(DTO.ServiceIndexDTO(
        name        = svc_name,
        owner_id    = jub.user_id,
        description = (
            f"Solución Xelhua: {sol_name} | Dataset: {DATASET} "
            f"| Workspace: {WORKSPACE}"
        ),
        public      = True,
        provider    = ENUM.ServiceProviderEnum.XELHUA,
        workflow    = DTO.WorkflowInlineDTO(name=f"wf-{slug}", stages=stages),
    ))
    if r.is_err:
        print(f"  ✗  ERROR index_service: {r.unwrap_err()}")
        return None

    resp = r.unwrap()
    print(f"  ✓  service_id={resp.service_id}  workflow_id={resp.workflow_id}")
    print(f"     stage_ids={resp.stage_ids}")
    return resp.service_id


# ── 9. Ejecutar solución en Xelhua ────────────────────────────────────────────

def run_solution(xel: Xelhua, dag_tree: list) -> list[str]:
    dag = DAG()
    dag._tree     = dag_tree
    dag._services = _collect_xel_services(dag_tree)

    print(f"  Desplegando en Xelhua ({len(dag._services)} BBs)...")
    token = xel.deploy(dag, workspace=WORKSPACE, force=True)

    print(f"  Esperando {BB_BOOT_WAIT}s (boot de contenedores)...")
    time.sleep(BB_BOOT_WAIT)

    print(f"  Ejecutando sobre '{DATASET}'...")
    result = xel.run(
        dag,
        dataset        = DATASET,
        workspace      = WORKSPACE,
        token_solution = token,
        force          = True,
    )
    try:
        result.wait(timeout=RUN_TIMEOUT)
        print(f"  ✓  Ejecución completada")
    except XelTimeoutError:
        print(f"   Timeout ({RUN_TIMEOUT}s) — descargando lo disponible")
    except XelhuaError as e:
        print(f"   Error parcial Xelhua: {e}")

    os.makedirs(TMP_DIR, exist_ok=True)
    result.download(TMP_DIR)

    files = [
        f for f in glob.glob(os.path.join(TMP_DIR, token, "**", "*"), recursive=True)
        if os.path.isfile(f)
    ]
    print(f"  {len(files)} archivo(s) en {TMP_DIR}/{token}/")

    try:
        result.remove_stack()
    except Exception:
        pass

    return files


# ── 10. Products de resultado ─────────────────────────────────────────────────

def expand_files(files: list[str]) -> list[str]:
    """Reemplaza zips por su contenido extraído; devuelve lista plana de rutas."""
    result = []
    for fpath in files:
        if zipfile.is_zipfile(fpath):
            extract_dir = fpath + "_extracted"
            os.makedirs(extract_dir, exist_ok=True)
            with zipfile.ZipFile(fpath) as zf:
                zf.extractall(extract_dir)
                extracted = [
                    os.path.join(extract_dir, m)
                    for m in zf.namelist()
                    if not m.endswith("/")
                ]
            print(f"  ZIP extraído: {os.path.basename(fpath)} → {len(extracted)} archivo(s)")
            result.extend(extracted)
        else:
            result.append(fpath)
    return result


async def create_result_products(jub, service_id: str, files: list[str]) -> int:
    svc_short   = service_id.replace("svc_", "")[:8]
    upload_list = expand_files(files)
    uploaded    = 0

    for fpath in upload_list:
        fname  = os.path.basename(fpath)
        pname  = f"xel-prod-out-{svc_short}-{slugify(fname.rsplit('.', 1)[0])}"
        pdesc  = f"Resultado Xelhua ({DATASET}): {fname}"

        r = await jub.create_product(DTO.ProductCreateDTO(
            name           = pname,
            description    = pdesc,
            observatory_id = OBSERVATORY_ID,
        ))
        if r.is_ok:
            pid = r.unwrap().product_id
            print(f"  ✓  Product '{pname}'  pid={pid}")
        elif is_conflict(r.unwrap_err()):
            prods_r = await jub.list_observatory_products(OBSERVATORY_ID)
            pid = next(
                (p.product_id for p in prods_r.unwrap() if p.name == pname), None
            ) if prods_r.is_ok else None
            if not pid:
                continue
            print(f"  ↩  Product ya existía  pid={pid}")
        else:
            print(f"  ✗  ERROR create_product ({fname}): {r.unwrap_err()}")
            continue

        up_r = await jub.upload_product(pid, fpath)
        if up_r.is_ok:
            print(f"    ✓ Upload '{fname}'  job_id={up_r.unwrap().job_id}")
            uploaded += 1
        else:
            print(f"    ✗ ERROR upload '{fname}': {up_r.unwrap_err()}")

    return uploaded


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    if DRY_RUN:
        print("MODO DRY RUN — se omiten ejecución Xelhua y uploads\n")

    source_id  = None
    service_id = None
    result_files: list[str] = []

    # ── 1. Conectar ───────────────────────────────────────────────────────────
    section("1 — Conectar")
    jub_r = await JubClientBuilder(api_url=JUB_URL, username=JUB_USER, password=JUB_PASS).build()
    if jub_r.is_err:
        print(f"ERROR JUB: {jub_r.unwrap_err()}")
        return
    jub = jub_r.unwrap()
    print(f"JUB     user_id={jub.user_id}  →  {JUB_URL}")

    xel = Xelhua(XEL_URL).login(XEL_USER, XEL_PASS)
    print(f"Xelhua  →  {XEL_URL}")
    bb_images = load_bb_images()

    try:
        # ── 2. Catálogos ──────────────────────────────────────────────────────
        section("2 — Catálogos")
        columns: list[str] = []
        if os.path.exists(DATASET_PATH):
            with open(DATASET_PATH, encoding="utf-8-sig", newline="") as f:
                all_cols = list(csv.DictReader(f).fieldnames or [])
            columns = [c for c in all_cols if c not in SKIP_COLS]
            print(f"  Columnas del CSV ({len(columns)}): {columns[:6]}… (+{max(0, len(columns)-6)} más)")
        else:
            print(f"   CSV no encontrado en disco — catálogo INTEREST estará vacío")

        spatial_cat_id, interest_cat_id, nacional_item_id, item_index = (
            await ensure_catalogs(jub, columns)
        )

        # ── 3. Observatory ────────────────────────────────────────────────────
        section("3 — Observatory")
        ok = await ensure_observatory(jub, spatial_cat_id, interest_cat_id)
        if not ok:
            return

        # ── 4. DataSource ─────────────────────────────────────────────────────
        section("4 — DataSource")
        source_id = await ensure_datasource(jub)
        if source_id:
            lr = await jub.link_datasource_to_observatory(OBSERVATORY_ID, source_id)
            if lr.is_ok:
                print(f"  ✓  DataSource enlazado al observatory")
            elif is_conflict(lr.unwrap_err()):
                print(f"  ↩  DataSource ya enlazado")
            else:
                print(f"  ✗  ERROR link_datasource: {lr.unwrap_err()}")

        # ── 5. DataRecords ────────────────────────────────────────────────────
        section("5 — DataRecords (ingestión CSV)")
        if source_id and nacional_item_id and item_index and not DRY_RUN:
            n_ing = await ingest_csv_records(jub, source_id, nacional_item_id, item_index)
            print(f"  Total ingestado: {n_ing} registros")
        elif DRY_RUN:
            print("  [DRY] Omitido")
        else:
            print(f"   Omitido (source_id={source_id}, "
                  f"nacional_item_id={nacional_item_id}, "
                  f"items={len(item_index)})")

        # ── 6. Recuperar DAG ──────────────────────────────────────────────────
        section("6 — Recuperar DAG de Xelhua")
        sol_detail = xel.solution.retrieve(SOLUTION_TOKEN)
        sol_name   = sol_detail.get("metadata", {}).get("name", "Flujo de diabetes - Graficas")
        dag_raw    = sol_detail.get("DAG", "[]")
        dag_tree   = normalize_dag(json.loads(dag_raw) if isinstance(dag_raw, str) else dag_raw)
        dag_nodes  = flatten_for_jub(dag_tree)

        print(f"  Solución: '{sol_name}'")
        for i, n in enumerate(dag_nodes, 1):
            print(f"  Stage {i}: {n['bb_name']}  action={n['action']}")

        # ── 7. Service en JUB ─────────────────────────────────────────────────
        section("7 — Indexar Service en JUB")
        service_id = await ensure_service(jub, sol_name, dag_nodes, bb_images)
        if service_id is None:
            return

        # ── 8. Enlazar Service → Observatory ──────────────────────────────────
        section("8 — Enlazar Service al Observatory")
        lr = await jub.link_service_to_observatory(OBSERVATORY_ID, service_id)
        if lr.is_ok:
            print(f"  ✓  Service enlazado al observatory")
        elif is_conflict(lr.unwrap_err()):
            print(f"  ↩  Ya enlazado")
        else:
            print(f"  ✗  ERROR: {lr.unwrap_err()}")

        # ── 9. Ejecutar en Xelhua ─────────────────────────────────────────────
        section("9 — Ejecutar solución en Xelhua")
        if DRY_RUN:
            print("  [DRY] Ejecución omitida")
        else:
            result_files = run_solution(xel, dag_tree)

        # ── 10. Products de resultado ─────────────────────────────────────────
        section("10 — Products de resultado en JUB")
        if result_files and not DRY_RUN:
            n_up = await create_result_products(jub, service_id, result_files)
            print(f"  Total subidos: {n_up} archivo(s)")
        else:
            print("  Sin archivos de resultado" if not DRY_RUN else "  [DRY] Omitido")

    finally:
        xel.logout()

    # ── Resumen ───────────────────────────────────────────────────────────────
    section("Resumen")
    print(f"  JUB URL      : {JUB_URL}")
    print(f"  Observatory  : {OBSERVATORY_ID}")
    print(f"  DataSource   : {source_id or '—'}")
    print(f"  Service      : {service_id or '—'}")
    print(f"  Resultados   : {len(result_files)} archivo(s)")
    if DRY_RUN:
        print(f"  [DRY RUN — no se ejecutó Xelhua ni se subieron archivos]")


if __name__ == "__main__":
    asyncio.run(main())
