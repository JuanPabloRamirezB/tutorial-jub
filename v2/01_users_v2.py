"""
Tutorial JUB V2 — Registro e Indexación de Usuario
===================================================

Registra un usuario nuevo en el sistema y verifica su acceso mediante autenticación.

Este paso:
  1. Envía una petición POST a /api/v2/users/signup para registrar al usuario 'invitado' con un payload predefinido.
  2. Valida la respuesta del servidor, manejando casos de éxito o informando si el usuario ya existe.
  3. Ejecuta una petición POST a /api/v2/users/auth para comprobar el inicio de sesión y obtener los datos de la sesión activa.

──────────────────────────────────────────────────────────────────────────────
CONCEPTO: Ciclo de Autenticación JUB V2
──────────────────────────────────────────────────────────────────────────────

  • Signup (/users/signup): Da de alta las credenciales y metadatos del usuario con un scope ('jub') y expiración ('1y') determinados.
  • Auth (/users/auth): Valida que las credenciales sean correctas y autoriza el acceso al sistema para los flujos posteriores.

Prerequisito:
    Servidor de la API JUB V2 ejecutándose en http://localhost:5000

Ejecutar:
    python tutorial-jub/v2/01_users_v2.py
"""

import requests

API_BASE_V2 = "http://localhost:5000/api/v2"
HEADERS = {"Content-Type": "application/json"}

# Credenciales personalizadas para registrar/indexar
USERNAME = "invitado"
PASSWORD = "invitado"

def registrar_e_indexar_usuario():
    print(f"Registrando usuario '{USERNAME}' en JUB V2 ")
    
    signup_payload = {
        "username": USERNAME,
        "first_name": USERNAME,
        "last_name": USERNAME,
        "email": f"{USERNAME}@example.com",
        "password": PASSWORD,
        "profile_photo_url": "",
        "scope": "jub",
        "expiration": "1y"
    }
    
    # 1. Intentar registrar el usuario (Signup)
    response = requests.post(f"{API_BASE_V2}/users/signup", json=signup_payload, headers=HEADERS)
    
    if response.status_code in [200, 201]:
        print(f"[EXITO] Usuario '{USERNAME}' registrado correctamente en la API.")
    elif response.status_code == 400 or "already exists" in response.text.lower():
        print(f"[INFO] El usuario '{USERNAME}' ya se encuentra registrado en el sistema.")
    else:
        print(f"[AVISO API] Respuesta de signup: {response.text}")

    # 2. Comprobar inicio de sesión (Auth) para obtener el token o verificar acceso
    login_payload = {
        "username": USERNAME,
        "password": PASSWORD,
        "scope": "jub",
        "expiration": "1y",
        "renew_token": False
    }
    
    auth_response = requests.post(f"{API_BASE_V2}/users/auth", json=login_payload, headers=HEADERS)
    
    if auth_response.status_code == 200:
        print(f"[AUTENTICADO] Inicio de sesión exitoso para '{USERNAME}'.")
        print(f"Datos de sesión: {auth_response.json()}")
    else:
        print(f"[ERROR] No se pudo autenticar: {auth_response.text}")

if __name__ == "__main__":
    registrar_e_indexar_usuario()