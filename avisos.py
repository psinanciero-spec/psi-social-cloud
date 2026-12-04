#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Revisa que no se este por cortar la publicacion, y avisa antes de que pase.

Existe porque las dos veces que se corto la publicacion nadie se entero: el
workflow falla en silencio y la cuenta queda muerta. A Psi Financiero le paso un
mes entero por un token vencido.

Mira dos cosas:
  1. Cuantos posteos quedan en cada cola.
  2. Si los tokens siguen vivos, y cuantos dias faltan para que haya que renovarlos.

Imprime una linea por problema. Si no hay problemas no imprime nada, y el
workflow no abre ningun issue.
"""
import datetime
import io
import json
import os
import sys

import requests

HOY = datetime.date.today()

# Cuando quedan menos que esto, hay que recargar.
# Ingrediente Psi (ex @psi.krea) volvio a estar activa desde el 07/10/2026:
# calendario fijo de 49 dias, no hace falta recargar cola, pero si avisar si
# el token muere o si algo quedo trabado.
COLAS = [
    ("Diamond reels (@diamondcleaning.gc)", "diamond-queue.json", 5, 15),
    ("Psi Financiero carruseles", "feed-queue.json", 1, 4),
    ("Psi Financiero reels", "psi-reels-queue.json", 1, 4),
]

# (env, nombre, fecha de renovacion o None si no vence, URL para chequear que vive)
TOKENS = [
    ("DIAMOND_IG_TOKEN", "Diamond (@diamondcleaning.gc)", "2026-10-15",
     "https://graph.instagram.com/v21.0/me"),
    ("PSI_FIN_TOKEN", "Psi Financiero (@psi.financiero)", "2026-10-25",
     "https://graph.instagram.com/v21.0/me"),
    # Token de usuario del sistema (nunca vence) desde el 04/12/2026 -- antes
    # era un token de Instagram Login que habia que renovar cada ~60 dias.
    # Usa graph.facebook.com y el ID de cuenta de negocio (17841468844385687),
    # no el ID de graph.instagram.com (27949964061276820) que usaban los
    # publicadores antes de ese cambio.
    ("PSI_KREA_TOKEN", "Ingrediente Psi (@psi.krea)", None,
     "https://graph.facebook.com/v21.0/17841468844385687"),
]

# Colas de Ingrediente Psi: no se recargan (calendario fijo), pero si quedan
# pendientes vencidos hace mas de 2 dias sin publicarse, algo esta trabado
# (cupo diario atascado, token muerto, error silencioso).
COLAS_VENCIDAS = [
    ("Ingrediente Psi - posteos", "ingrediente-psi-queue.json"),
    ("Ingrediente Psi - historias", "ingrediente-psi-historias-queue.json"),
    ("Ingrediente Psi - frases", "ingrediente-psi-frases-queue.json"),
    ("Ingrediente Psi - series tematicas", "ingrediente-psi-historias-tematicas-queue.json"),
]

DIAS_AVISO = 12   # avisa con margen para que no llegue justo

problemas = []

# ---- Colas ----
for nombre, archivo, porDia, minimo in COLAS:
    if not os.path.exists(archivo):
        continue
    with io.open(archivo, encoding="utf-8-sig") as f:
        cola = json.load(f)
    quedan = sum(1 for x in cola if x.get("status") == "pending")
    dias = quedan // porDia if porDia else quedan
    if quedan <= minimo:
        problemas.append(
            "**%s**: quedan %d posteos (%d dias). Recargar la cola."
            % (nombre, quedan, dias))

# ---- Tokens ----
for env, nombre, renovar, check_url in TOKENS:
    token = os.environ.get(env)
    if not token:
        continue
    try:
        r = requests.get(check_url,
                         params={"fields": "id,username", "access_token": token},
                         timeout=30)
        if "username" not in r.json():
            problemas.append(
                "**%s**: el token NO SIRVE MAS. No se esta publicando nada. "
                "Hay que reautorizar y actualizar el secret `%s`." % (nombre, env))
            continue
    except requests.RequestException as e:
        problemas.append("**%s**: no se pudo chequear el token (%s)." % (nombre, e))
        continue

    if renovar:
        faltan = (datetime.date.fromisoformat(renovar) - HOY).days
        if faltan <= DIAS_AVISO:
            problemas.append(
                "**%s**: el token vence en %d dias (%s). Renovarlo antes o la "
                "cuenta deja de publicar sin avisar." % (nombre, faltan, renovar))

# ---- Pendientes vencidos de Ingrediente Psi (atascados) ----
AHORA = datetime.datetime.now(datetime.timezone.utc)
for nombre, archivo in COLAS_VENCIDAS:
    if not os.path.exists(archivo):
        continue
    with io.open(archivo, encoding="utf-8-sig") as f:
        cola = json.load(f)
    atascados = 0
    for x in cola:
        if x.get("status") != "pending":
            continue
        try:
            publicar_en = datetime.datetime.fromisoformat(x["publicar_en"])
        except (KeyError, ValueError):
            continue
        if (AHORA - publicar_en).days >= 2:
            atascados += 1
    if atascados:
        problemas.append(
            "**%s**: hay %d pendientes vencidos hace mas de 2 dias sin publicarse. "
            "Revisar el log del workflow, puede ser el token o el cupo diario atascado."
            % (nombre, atascados))

# ---- Items trabados en 'publicando' (lock de git no se pudo confirmar) ----
for nombre, archivo in COLAS_VENCIDAS:
    if not os.path.exists(archivo):
        continue
    with io.open(archivo, encoding="utf-8-sig") as f:
        cola = json.load(f)
    trabados = []
    for x in cola:
        if x.get("status") != "publicando":
            continue
        try:
            desde = datetime.datetime.strptime(x["lock_desde"], "%Y-%m-%d %H:%M:%S")
            desde = desde.replace(tzinfo=datetime.timezone.utc)
        except (KeyError, ValueError):
            desde = None
        if desde is None or (AHORA - desde).total_seconds() >= 20 * 60:
            trabados.append(x.get("dia") or x.get("archivo") or x.get("serie"))
    if trabados:
        problemas.append(
            "**%s**: %d item(s) quedaron en 'publicando' hace mas de 20 min (%s). "
            "Puede que ya se haya publicado en Instagram pero no se guardo el estado -- "
            "revisar a mano antes de tocar nada, para no duplicar."
            % (nombre, len(trabados), ", ".join(str(t) for t in trabados)))

if problemas:
    print("\n".join("- " + p for p in problemas))
    sys.exit(0)
