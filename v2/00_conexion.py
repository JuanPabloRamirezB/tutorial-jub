"""
Tutorial JUB — 00: Conexión
===========================

JUB (Joint Unified Bus) es un hub de datos que organiza información bajo el
modelo STORI: Spatial, Temporal, Observable, Reference e Interest.

El cliente Python es ASÍNCRONO. Todas sus operaciones devuelven un tipo
`Result[T, E]` que nunca lanza excepciones — el error viene envuelto.

Patrón de uso:
    result = await client.alguna_operacion(...)
    if result.is_err:
        print(result.unwrap_err())   # manejo de error
    else:
        data = result.unwrap()       # valor exitoso

Ejecutar:
    python tutorial-jub/v2/00_conexion.py
"""


import asyncio
import os
import requests

from jub.client.v2 import JubClientBuilder

JUB_URL  = os.environ.get("JUB_API_URL",  "http://localhost:5000")
JUB_USER = os.environ.get("JUB_USERNAME", "invitado")
JUB_PASS = os.environ.get("JUB_PASSWORD", "invitado")


async def main():
    print("── Conectando a JUB ─────────────────────────────────")
    print(f"  URL  : {JUB_URL}")
    print(f"  User : {JUB_USER}")

    # JubClientBuilder autentica y construye el cliente en un solo paso.
    # Devuelve Result[JubClient, Exception] — nunca lanza.
    result = await JubClientBuilder(
        api_url  = JUB_URL,
        username = JUB_USER,
        password = JUB_PASS,
    ).build()

    if result.is_err:
        print(f"\n  ERROR: {result.unwrap_err()}")
        return

    client = result.unwrap()
    print(f"\n  Conectado correctamente")
    print(f"  user_id : {client.user_id}")

    # ── Consultar información del usuario actual V2 ────────
    try:
        auth_res = requests.post(
            f"{JUB_URL}/api/v2/users/auth",
            json={"username": JUB_USER, "password": JUB_PASS, "scope": "jub", "expiration": "1h", "renew_token": False},
            headers={"Content-Type": "application/json"}
        )
        if auth_res.status_code == 200:
            auth_data = auth_res.json()
            secret_key = auth_data.get("temporal_secret_key")
            profile = auth_data.get("user_profile", {})
            print(f"  Usuario activo : {profile.get('username')} ({profile.get('email')})")
    except Exception:
        pass

    # ── Verificar acceso a los recursos principales ───────────────
    print("\n── Recursos disponibles ─────────────────────────────")

    obs_r   = await client.list_observatories(limit=50)
    cats_r  = await client.list_catalogs()
    prods_r = await client.list_products(limit=50)
    svcs_r  = await client.list_services(limit=50)

    obs   = obs_r.unwrap()   if obs_r.is_ok   else []
    cats  = cats_r.unwrap()  if cats_r.is_ok  else []
    prods = prods_r.unwrap() if prods_r.is_ok else []
    svcs  = svcs_r.unwrap()  if svcs_r.is_ok  else []

    print(f"  Observatories : {len(obs)}")
    print(f"  Catalogs      : {len(cats)}")
    print(f"  Products      : {len(prods)}")
    print(f"  Services      : {len(svcs)}")

    print("\n  Observatories:")
    for o in obs:
        print(f"    {o.observatory_id:<30}  {o.title}")

    print("\n── Conexión verificada. Listo para indexar. ─────────")


if __name__ == "__main__":
    asyncio.run(main())