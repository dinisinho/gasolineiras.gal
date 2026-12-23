#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import logging
from os import getenv

from flask import Flask, render_template, request, url_for
from waitress import serve

from functions import (COMBUSTIBLE_DEFECTO, HORAS_ENTRE_DESCARGAS, COMBUSTIBLES, NOMES_COMBUSTIBLES, ErroDatos,
                       inicia_actualizacion, obter_datos, ordena_por_prezo, preto_de, resumo)

TEXTO_DOAZON_DEFECTO = "Manter esta web ten algún que outro gasto. Se queres e podes, axúdanos a sufragalos."
URL_DOAZON = "https://www.paypal.com/donate/?hosted_button_id=RL3C39CGS6QQG"
RADIO_PRETO_KM = 10
MAX_GALIZA = 20
MAX_PRETO = 40

app = Flask(__name__)


@app.context_processor
def variables_comuns():
    aviso = (getenv('AVISO_DOAZON') or '').strip().lower() in ('true', '1', 'si', 'sí', 'yes')
    return {
        'aviso_doazon': aviso,
        # TEXTO_DOAZON só se usa no aviso destacado (AVISO_DOAZON=true);
        # a caixa discreta do final leva sempre o texto xenérico
        'texto_doazon': (getenv('TEXTO_DOAZON') or TEXTO_DOAZON_DEFECTO),
        'texto_doazon_defecto': TEXTO_DOAZON_DEFECTO,
        'url_doazon': URL_DOAZON,
        'frecuencia': texto_frecuencia(HORAS_ENTRE_DESCARGAS),
    }


def texto_frecuencia(horas):
    if horas < 1:
        return f"cada {round(horas * 60)} minutos"
    if horas == 1:
        return "cada hora"
    return f"cada {horas:g} horas".replace('.', ',')


@app.template_filter('prezo')
def filtro_prezo(valor):
    return f"{valor:.3f}".replace('.', ',')


@app.template_filter('euros')
def filtro_euros(valor):
    return f"{valor:.2f}".replace('.', ',')


@app.template_filter('km')
def filtro_km(valor):
    if valor < 10:
        return f"{valor:.1f}".replace('.', ',')
    return f"{valor:.0f}"


def _coordenada(nome, minimo, maximo):
    try:
        valor = float(request.args.get(nome, ''))
    except ValueError:
        return None
    return valor if minimo <= valor <= maximo else None


def _xunta_nomes(nomes):
    if len(nomes) > 1:
        return f"{', '.join(nomes[:-1])} e {nomes[-1]}"
    return nomes[0] if nomes else ''


@app.route('/')
def index():
    datos = obter_datos()

    combustible = request.args.get('combustible', COMBUSTIBLE_DEFECTO)
    if combustible not in NOMES_COMBUSTIBLES:
        combustible = COMBUSTIBLE_DEFECTO

    ids_concellos = [c for c in request.args.getlist('c') if c in datos['nomes_concellos']]
    latitude = _coordenada('lat', -90, 90)
    lonxitude = _coordenada('lon', -180, 180)

    if latitude is not None and lonxitude is not None:
        modo = 'preto'
        lugar = 'preto de ti'
        candidatas = preto_de(datos['gasolineiras'], latitude, lonxitude, RADIO_PRETO_KM)
        lista, sen_combustible = ordena_por_prezo(candidatas, combustible)
        lista_resumo = lista
        lista = lista[:MAX_PRETO]
        ids_concellos = []
    elif ids_concellos:
        modo = 'concellos'
        lugar = 'en ' + _xunta_nomes([datos['nomes_concellos'][c] for c in ids_concellos])
        candidatas = [g for g in datos['gasolineiras'] if g['id_concello'] in ids_concellos]
        lista, sen_combustible = ordena_por_prezo(candidatas, combustible)
        lista_resumo = lista
    else:
        modo = 'galiza'
        lugar = 'en toda Galiza'
        lista, _ = ordena_por_prezo(datos['gasolineiras'], combustible)
        # O resumo (máis barata, media e máis cara) faise con todas as de Galiza, non só coas da lista
        lista_resumo = lista
        lista = lista[:MAX_GALIZA]
        sen_combustible = 0

    # A media de Galiza amósase sempre, tamén nas buscas por concello ou "preto de min"
    if modo == 'galiza':
        media_galiza = resumo(lista_resumo)['media'] if lista_resumo else None
    else:
        todas, _ = ordena_por_prezo(datos['gasolineiras'], combustible)
        media_galiza = resumo(todas)['media'] if todas else None

    # Ligazóns para cambiar de combustible mantendo a busca
    parametros = {}
    if modo == 'preto':
        parametros = {'lat': f"{latitude:.5f}", 'lon': f"{lonxitude:.5f}"}
    elif modo == 'concellos':
        parametros = {'c': ids_concellos}
    combustibles = [
        {'clave': clave, 'nome': nome, 'activo': clave == combustible,
         'url': url_for('index', combustible=clave, **parametros)}
        for clave, nome, *_ in COMBUSTIBLES
    ]

    mapa = [
        {'n': i + 1, 'nome': g['nome'], 'enderezo': g['enderezo'], 'lat': g['latitude'],
         'lon': g['lonxitude'], 'prezo': filtro_prezo(g['prezo'])}
        for i, g in enumerate(lista)
    ]

    return render_template(
        'index.html',
        modo=modo,
        lugar=lugar,
        combustible=combustible,
        nome_combustible=NOMES_COMBUSTIBLES[combustible],
        combustibles=combustibles,
        concellos=datos['concellos'],
        seleccionados=ids_concellos,
        gasolineiras=lista,
        sen_combustible=sen_combustible,
        resumo=resumo(lista_resumo),
        total_resumo=len(lista_resumo),
        media_galiza=media_galiza,
        actualizado=datos['actualizado'],
        fonte=datos['fonte'],
        url_fonte=datos.get('url_fonte'),
        mapa=mapa,
        posicion={'lat': latitude, 'lon': lonxitude} if modo == 'preto' else None,
        radio_km=RADIO_PRETO_KM,
    )


@app.route('/sobre/')
def sobre():
    return render_template('sobre.html')


@app.errorhandler(ErroDatos)
def erro_datos(_erro):
    return render_template('erro.html'), 503


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    # Descargamos os datos ao arrancar, sen agardar pola primeira visita
    inicia_actualizacion()
    if getenv('DEBUG') == 'true':
        app.run(debug=True, host="0.0.0.0")
    else:
        serve(app)
