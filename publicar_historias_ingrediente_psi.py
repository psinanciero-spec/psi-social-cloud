#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
INGREDIENTE PSI - Publicador de historias en la nube (GitHub Actions).

Cada historia reusa la imagen del posteo (ya en 1080x1920, sin texto ni pie)
y se publica aprox. 3 semanas despues de ese posteo, nunca el mismo dia.
Igual que el publicador de posteos: solo publica si ya vencio, nunca mas de
una por corrida.
"""
import datetime
import json
import os
import random
import sys
import time

import requests

from cupo_diario import hay_cupo, publicados_hoy, CUPO_MAX
from git_lock import asegurar_commit, reservar_item

TOKEN      = os.environ["PSI_KREA_TOKEN"]
IG_USER_ID = "27949964061276820"
QUEUE_FILE = "ingrediente-psi-historias-queue.json"
GRAPH      = "https://graph.instagram.com/v21.0"
RAW_BASE   = "https://raw.githubusercontent.com/psinanciero-spec/psi-social-cloud/main/"

ARG = datetime.timezone(datetime.timedelta(hours=-3))


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def main():
    with open(QUEUE_FILE, encoding="utf-8-sig") as f:
        cola = json.load(f)

    ahora = datetime.datetime.now(datetime.timezone.utc)

    vencidas = []
    for h in cola:
        if h["status"] != "pending":
            continue
        publicar_en = datetime.datetime.fromisoformat(h["publicar_en"])
        if publicar_en <= ahora:
            vencidas.append((publicar_en, h))

    if not vencidas:
        log("No hay historias vencidas para publicar todavia.")
        return

    vencidas.sort(key=lambda t: t[0])
    _, nxt = vencidas[0]

    # Nunca publicar de madrugada: si la corrida (por un atraso de Github
    # Actions) cae fuera de 12:00-23:30 ARG, se espera a la proxima.
    hora_arg_ahora = ahora.astimezone(ARG).time()
    if not (datetime.time(12, 0) <= hora_arg_ahora <= datetime.time(23, 30)):
        log(f"Son las {hora_arg_ahora.strftime('%H:%M')} ARG, fuera de la ventana permitida "
            f"(12:00 a 23:30 ARG). No se publica de madrugada, se reintenta en la proxima corrida.")
        return

    if not hay_cupo():
        log(f"Cupo diario alcanzado ({publicados_hoy()}/{CUPO_MAX} entre posteos+historias+frases). Se reintenta manana.")
        return

    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        espera = random.randint(0, 20 * 60)
        log(f"Esperando {espera // 60} min {espera % 60} s para no publicar siempre a la misma hora exacta.")
        time.sleep(espera)

    dia_objetivo = nxt["dia"]

    def idx_fn(c):
        for i, x in enumerate(c):
            if x["dia"] == dia_objetivo:
                return i
        return None

    cola, idx = reservar_item(QUEUE_FILE, idx_fn, log)
    if cola is None:
        return
    nxt = cola[idx]

    archivo = nxt.get("archivo") or nxt["archivos"][0]
    url = RAW_BASE + archivo
    log(f"Historia a publicar: dia {nxt['dia']} | {url}")

    r = requests.post(f"{GRAPH}/{IG_USER_ID}/media", data={
        "media_type": "STORIES",
        "image_url": url,
        "access_token": TOKEN,
    }, timeout=120)
    j = r.json()
    if "id" not in j:
        log(f"ERROR creando container de historia: {j}"); sys.exit(1)
    creation_id = j["id"]
    log(f"  Creation ID: {creation_id}")
    time.sleep(3)

    published = False
    for i in range(6):
        r = requests.post(f"{GRAPH}/{IG_USER_ID}/media_publish",
                          data={"creation_id": creation_id, "access_token": TOKEN},
                          timeout=120)
        j = r.json()
        if "id" in j:
            log(f"PUBLICADA OK: dia {nxt['dia']} | Story ID: {j['id']}")
            published = True
            break
        log(f"  Intento publish {i} fallo ({j}), reintento en 15s")
        time.sleep(15)

    if not published:
        log(f"FALLO la publicacion de la historia del dia {nxt['dia']}. Queda reservada "
            f"(status 'publicando') para revisar a mano -- no se reintenta sola.")
        sys.exit(1)

    cola[idx]["status"] = "published"
    cola[idx]["publicado"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(cola, f, ensure_ascii=False, indent=2)
    if not asegurar_commit(f"Historia de Ingrediente Psi publicada (dia {nxt['dia']})"):
        log("ALERTA: se publico en Instagram pero no se pudo guardar el estado final. Revisar a mano.")

    quedan = sum(1 for x in cola if x["status"] == "pending")
    log(f"Cola actualizada. Historias pendientes: {quedan}")


if __name__ == "__main__":
    main()
