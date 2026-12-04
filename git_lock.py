#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lock de 2 fases para evitar publicar el mismo item dos veces si dos corridas
se superponen (paso a paso, no en teoria: el 02-03/12 un posteo salio repetido
en Instagram porque la corrida programada y el disparo externo de
cron-job.org cayeron casi juntos, y el commit de "ya publicado" de una de las
dos se perdio en un push fallido -- la cola quedaba mostrando "pending" para
la siguiente corrida, que lo volvia a subir).

Regla: antes de llamar a la API de Instagram, el publicador reserva el item
(status="publicando") y lo asegura en remoto. Si no se puede asegurar, se
aborta ANTES de publicar -- nunca despues. Asi, en el peor caso se pierde un
ciclo, pero nunca se duplica un posteo real.
"""
import json
import os
import subprocess
import time


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def asegurar_commit(mensaje, intentos=3):
    """Comitea y pushea los cambios locales. Devuelve True si quedo
    asegurado en remoto, False si no se pudo pese a reintentar."""
    _git("config", "user.name", "ingrediente-psi-bot")
    _git("config", "user.email", "bot@users.noreply.github.com")
    _git("add", "-A")
    if _git("diff", "--staged", "--quiet").returncode == 0:
        return True
    _git("commit", "-m", mensaje)
    for _ in range(intentos):
        if _git("pull", "--rebase", "--autostash", "origin", "main").returncode == 0:
            if _git("push").returncode == 0:
                return True
        time.sleep(5)
    return False


def reservar_item(queue_file, idx_fn, log):
    """idx_fn(cola) -> indice del item a reservar, o None si no esta. OJO:
    idx_fn debe ubicar el item SOLO por su identidad (dia/archivo/serie),
    nunca por status -- se llama dos veces, y la segunda vez el item ya
    esta en "publicando" (recien puesto por esta misma corrida). Filtrar
    por status=="pending" ahi hace que nunca se vuelva a encontrar y que
    toda corrida aborte creyendo que "otra corrida se adelanto" (asi
    quedaron trabadas las 4 colas el 03-04/12/2026).

    Relee el archivo, marca 'publicando' con el run id de esta corrida,
    intenta asegurarlo, y vuelve a leer para confirmar que el lock es
    nuestro (por si otra corrida gano la carrera). Devuelve (cola, idx)
    si quedamos con el lock, o (None, None) si hay que abortar sin publicar."""
    run_id = os.environ.get("GITHUB_RUN_ID", "local") + ":" + os.environ.get("GITHUB_RUN_ATTEMPT", "1")

    with open(queue_file, encoding="utf-8-sig") as f:
        cola = json.load(f)
    idx = idx_fn(cola)
    if idx is None:
        return None, None

    cola[idx]["status"] = "publicando"
    cola[idx]["lock_run_id"] = run_id
    cola[idx]["lock_desde"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(queue_file, "w", encoding="utf-8") as f:
        json.dump(cola, f, ensure_ascii=False, indent=2)

    if not asegurar_commit(f"Lock: reservando item para publicar ({run_id})"):
        log("No se pudo asegurar el lock por git despues de reintentar. "
            "Se aborta ESTA corrida sin publicar nada, para no arriesgar un duplicado. "
            "Se reintenta en la proxima corrida.")
        return None, None

    # Releer para confirmar que el lock quedo con nuestro run_id (por si otra
    # corrida gano la carrera de push). Se vuelve a ubicar el item con el
    # mismo idx_fn -- funciona porque idx_fn ubica por identidad, no por
    # status, asi que encuentra el item aunque ya este en "publicando".
    with open(queue_file, encoding="utf-8-sig") as f:
        cola = json.load(f)
    idx2 = idx_fn(cola)
    if idx2 is None or cola[idx2].get("lock_run_id") != run_id:
        log("Otra corrida se adelanto con el lock de este item. Se aborta sin publicar.")
        return None, None

    return cola, idx2
