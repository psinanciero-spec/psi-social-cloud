#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
INGREDIENTE PSI - Publicador de frases (imagen + pie) en la nube.
3 por dia (08:00, 13:30, 22:00 ARG), independiente del posteo principal
y de las historias. Solo publica si ya vencio su horario, nunca mas de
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
QUEUE_FILE = "ingrediente-psi-frases-queue.json"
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
    for i, p in enumerate(cola):
        if p["status"] != "pending":
            continue
        if datetime.datetime.fromisoformat(p["publicar_en"]) <= ahora:
            vencidas.append((p["publicar_en"], i, p))

    if not vencidas:
        log("No hay frases vencidas para publicar todavia.")
        return

    vencidas.sort(key=lambda t: t[0])
    _, idx, nxt = vencidas[0]

    # Nunca publicar de madrugada: si la corrida (por un atraso de Github
    # Actions) cae fuera de 07:00-23:30 ARG, se espera a la proxima.
    hora_arg_ahora = ahora.astimezone(ARG).time()
    if not (datetime.time(7, 0) <= hora_arg_ahora <= datetime.time(23, 30)):
        log(f"Son las {hora_arg_ahora.strftime('%H:%M')} ARG, fuera de la ventana permitida "
            f"(07:00 a 23:30 ARG). No se publica de madrugada, se reintenta en la proxima corrida.")
        return

    if not hay_cupo():
        log(f"Cupo diario alcanzado ({publicados_hoy()}/{CUPO_MAX} entre posteos+historias+frases). Se reintenta manana.")
        return

    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        espera = random.randint(0, 20 * 60)
        log(f"Esperando {espera // 60} min {espera % 60} s para no publicar siempre a la misma hora exacta.")
        time.sleep(espera)

    archivo_objetivo = nxt["archivo"]

    def idx_fn(c):
        for i, x in enumerate(c):
            if x["archivo"] == archivo_objetivo and x["status"] == "pending":
                return i
        return None

    cola, idx = reservar_item(QUEUE_FILE, idx_fn, log)
    if cola is None:
        return
    nxt = cola[idx]

    url = RAW_BASE + nxt["archivo"]
    log(f"Frase a publicar: {nxt['fecha']} {nxt['hora_argentina']} | {url}")

    r = requests.post(f"{GRAPH}/{IG_USER_ID}/media", data={
        "image_url": url,
        "caption": nxt["pie"],
        "access_token": TOKEN,
    }, timeout=120)
    j = r.json()
    if "id" not in j:
        log(f"ERROR creando media: {j}"); sys.exit(1)
    creation_id = j["id"]
    log(f"  Creation ID: {creation_id}")
    time.sleep(5)

    published = False
    for i in range(8):
        r = requests.post(f"{GRAPH}/{IG_USER_ID}/media_publish",
                          data={"creation_id": creation_id, "access_token": TOKEN},
                          timeout=120)
        j = r.json()
        if "id" in j:
            log(f"PUBLICADA OK: {nxt['fecha']} {nxt['hora_argentina']} | Post ID: {j['id']}")
            published = True
            break
        log(f"  Intento publish {i} fallo ({j}), reintento en 20s")
        time.sleep(20)

    if not published:
        log("FALLO la publicacion. Queda reservada (status 'publicando') para revisar a mano -- "
            "no se reintenta sola, para no arriesgar un duplicado.")
        sys.exit(1)

    cola[idx]["status"] = "published"
    cola[idx]["publicado"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(cola, f, ensure_ascii=False, indent=2)
    if not asegurar_commit(f"Frase de Ingrediente Psi publicada ({nxt['archivo']})"):
        log("ALERTA: se publico en Instagram pero no se pudo guardar el estado final. Revisar a mano.")

    quedan = sum(1 for x in cola if x["status"] == "pending")
    log(f"Cola actualizada. Frases pendientes: {quedan}")


if __name__ == "__main__":
    main()
