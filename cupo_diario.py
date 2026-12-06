#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tope diario COMPARTIDO entre las 4 colas de Ingrediente Psi (posteos,
historias, frases y series tematicas). Sin esto, si las cuatro colas
tienen algo pendiente el mismo dia, la cuenta podria recibir varias
publicaciones de mas -- mas de lo que le hizo falta a Diamond para que
Instagram le pusiera un checkpoint el 01-04/10/2026.

CUPO_MAX es el techo duro: ningun dia, sumando las 4 colas, se publica
mas que eso. Si ya se llego al tope, el publicador de turno espera a la
proxima corrida (no se pierde nada, solo se corre un dia).
"""
import datetime
import json
import os

ARG = datetime.timezone(datetime.timedelta(hours=-3))
CUPO_MAX = 5

POSTEOS_QUEUE = "ingrediente-psi-queue.json"

COLAS = [
    POSTEOS_QUEUE,
    "ingrediente-psi-historias-queue.json",
    "ingrediente-psi-frases-queue.json",
    "ingrediente-psi-historias-tematicas-queue.json",
]

# Los posteos (carruseles/placas, el contenido principal) disparan mas tarde
# en el dia (18:00/21:00 ARG) que historias y frases (desde las 08:00) -- sin
# esto, esas dos se comen el cupo compartido antes de que le toque el turno
# al posteo, y el dia termina sin carrusel (bug real del 05-06/12/2026).
# Reservar 2 lugares asegura que los posteos siempre tengan su lugar,
# dejando el resto (3) para historias+frases+series.
RESERVADO_POSTEOS = 2


def hoy_arg():
    return datetime.datetime.now(ARG).date()


def _publicados_hoy_en(nombre):
    if not os.path.exists(nombre):
        return 0
    hoy = hoy_arg().isoformat()
    with open(nombre, encoding="utf-8-sig") as f:
        cola = json.load(f)
    total = 0
    for item in cola:
        if item.get("status") != "published":
            continue
        pub = item.get("publicado")
        if not pub:
            continue
        try:
            # 'publicado' se guarda en UTC (hora del runner); se pasa a ARG.
            utc = datetime.datetime.strptime(pub, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=datetime.timezone.utc)
            if utc.astimezone(ARG).date().isoformat() == hoy:
                total += 1
        except ValueError:
            continue
    return total


def publicados_hoy():
    return sum(_publicados_hoy_en(nombre) for nombre in COLAS)


def hay_cupo(es_posteo=False):
    total = publicados_hoy()
    if total >= CUPO_MAX:
        return False
    if es_posteo:
        return True
    # Historias/frases/series no pueden consumir el cupo reservado a posteos.
    otros = total - _publicados_hoy_en(POSTEOS_QUEUE)
    return otros < (CUPO_MAX - RESERVADO_POSTEOS)
