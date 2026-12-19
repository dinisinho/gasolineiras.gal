import csv
import io
import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger(__name__)

URLBASE = 'https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes'
URL_PRECIOSGASOLINA = 'https://preciosgasolina.es/datos/gasolineras-hoy.csv'
URL_XEOPORTAL = 'https://geoportalgasolineras.es/geoportal/rest/busquedaEstaciones'
ID_GALIZA = '12'
PROVINCIAS_GALIZA = ['15', '27', '32', '36']
# Horas entre descargas (por defecto catro ao día). Os prezos non cambian tan a miúdo
# e así non se sobrecargan os servizos do Ministerio.
HORAS_ENTRE_DESCARGAS = float(os.getenv('HORAS_ENTRE_DESCARGAS') or 6)
CACHE_SEGUNDOS = int(HORAS_ENTRE_DESCARGAS * 3600)
REINTENTO_SEGUNDOS = 5 * 60
TIMEOUT_SEGUNDOS = 60
XEOPORTAL_INTENTOS = 6
XEOPORTAL_ESPERA = 10
FICHEIRO_CACHE = os.getenv('FICHEIRO_CACHE') or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'datos', 'cache.json')
CABECEIRAS = {'User-Agent': 'gasolineiras.gal (+https://github.com/dinisinho/gasolineiras.gal)'}

FONTE_REST = 'API REST do Ministerio'
FONTE_XEOPORTAL = 'Xeoportal de gasolineiras do Ministerio'
FONTE_PRECIOSGASOLINA = 'Gasolina hoy (preciosgasolina.es), con datos do Ministerio. Licenza CC BY 4.0'
# Ligazóns que hai que amosar xunto á fonte (preciosgasolina.es pídeo na súa licenza)
URLS_FONTES = {FONTE_PRECIOSGASOLINA: 'https://preciosgasolina.es/datos/'}

# (clave na URL, nome que se amosa, campo da API REST, id do produto no Xeoportal, columna en preciosgasolina.es)
COMBUSTIBLES = [
    ('gasoleo_a', 'Gasóleo A', 'Precio Gasoleo A', 4, 'gasoleo_a_eur_l'),
    ('gasolina_95', 'Gasolina 95', 'Precio Gasolina 95 E5', 1, 'gasolina_95_eur_l'),
    ('gasolina_98', 'Gasolina 98', 'Precio Gasolina 98 E5', 3, 'gasolina_98_eur_l'),
    ('gasoleo_premium', 'Gasóleo Premium', 'Precio Gasoleo Premium', 5, 'gasoleo_premium_eur_l'),
    ('gasoleo_b', 'Gasóleo B', 'Precio Gasoleo B', 6, 'gasoleo_b_eur_l'),
]
NOMES_COMBUSTIBLES = {c[0]: c[1] for c in COMBUSTIBLES}
COMBUSTIBLE_DEFECTO = 'gasoleo_a'

PALABRAS_MINUSCULAS = {'a', 'o', 'as', 'os', 'e', 'de', 'do', 'da', 'dos', 'das', 'en', 'no', 'na', 'nos', 'nas', 'km', 'y', 'del', 'la', 'el', 'los', 'las'}


class ErroDatos(Exception):
    """Non foi posible obter os datos do Ministerio."""


def galeguiza(cadea):
    substitucions = (
        (r"^CALLE$", "RÚA"),
        (r"^CL$", "RÚA"),
        (r"^PLAZA$", "PRAZA"),
        (r"^C/$", "R/"),
        (r"^LA$", "A"),
        (r"^\(LA\)$", "(A)"),
        (r"^\(EL\)$", "(O)"),
        (r"^EL$", "O"),
        (r"^LOS$", "OS"),
        (r"^LAS$", "AS"),
        (r"^DEL$", "DO"),
        (r"^CR$", "ESTRADA"),
        (r"^CARRETERA$", "ESTRADA"),
        (r"^CAMINO$", "CAMIÑO"),
        (r"^AÉROPUERTO$", "AEROPORTO"),
        (r"^AEROPUERTO$", "AEROPORTO"),
        (r"^BAJO$", "BAIXO"),
        (r"FINISTERRE", "FISTERRA"),
        (r"^Y$", "E"),
        (r"Y", "I"),
    )

    lista = cadea.split()
    for a, b in substitucions:
        lista = [re.sub(a, b, item, flags=re.IGNORECASE) for item in lista]

    resultado = " ".join(lista)
    # Contraccións: "DE A" -> "DA", "EN O" -> "NO"...
    resultado = re.sub(r"\bDE (AS|OS|A|O)\b", lambda m: "D" + m.group(1), resultado, flags=re.IGNORECASE)
    resultado = re.sub(r"\bEN (AS|OS|A|O)\b", lambda m: "N" + m.group(1), resultado, flags=re.IGNORECASE)
    return resultado


def capitaliza(cadea):
    """Pasa un texto en maiúsculas a maiúscula inicial, deixando en minúscula artigos e preposicións."""
    palabras = cadea.lower().split()
    resultado = []
    for i, palabra in enumerate(palabras):
        if any(c.isdigit() for c in palabra) or '/' in palabra or '.' in palabra:
            # Códigos de estrada (N-540), "S/N", "R/", "E.S."...
            resultado.append(palabra.upper())
        elif i > 0 and palabra in PALABRAS_MINUSCULAS:
            resultado.append(palabra)
        elif palabra.startswith('('):
            resultado.append('(' + palabra[1:].capitalize())
        else:
            resultado.append(palabra.capitalize())
    return ' '.join(resultado)


def nome_concello(municipio):
    """'CORUÑA (A)' -> 'A Coruña'."""
    nome = capitaliza(galeguiza(municipio.upper()))
    m = re.match(r'^(.*) \((A|O|As|Os)\)$', nome)
    if m:
        nome = f"{m.group(2)} {m.group(1)}"
    return nome


def chave_orde(texto):
    """Chave para ordenar alfabeticamente sen ter en conta tiles nin artigos."""
    sen_tiles = unicodedata.normalize('NFD', texto.lower())
    sen_tiles = ''.join(c for c in sen_tiles if unicodedata.category(c) != 'Mn')
    return re.sub(r'^(a|o|as|os) ', '', sen_tiles)


def slug(texto):
    """'A Coruña' -> 'a-coruna'. Úsase como identificador do concello nas URL."""
    sen_tiles = unicodedata.normalize('NFD', texto.lower())
    sen_tiles = ''.join(c for c in sen_tiles if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9]+', '-', sen_tiles).strip('-')


def _numero(valor):
    if isinstance(valor, (int, float)):
        return float(valor)
    valor = (valor or '').strip().replace(',', '.')
    try:
        return float(valor)
    except ValueError:
        return None


def _gasolineira(id_, rotulo, direccion, localidade, municipio, horario, latitude, lonxitude):
    rotulo = (rotulo or '').strip()
    concello = nome_concello(municipio or '')
    return {
        'id': str(id_),
        'nome': capitaliza(rotulo) if rotulo.isupper() and len(rotulo) > 3 else rotulo,
        'enderezo': capitaliza(galeguiza((direccion or '').upper())),
        'localidade': capitaliza(galeguiza((localidade or '').strip().upper())),
        'id_concello': slug(concello),
        'concello': concello,
        'horario': (horario or '').strip(),
        'latitude': latitude,
        'lonxitude': lonxitude,
        'prezos': {c[0]: None for c in COMBUSTIBLES},
    }


def le_gasolineira(datos):
    """Converte un rexistro da API REST nun dicionario propio. Devolve None se non vende ao público."""
    if (datos.get('Tipo Venta') or '').upper() != 'P':
        return None
    latitude = _numero(datos.get('Latitud'))
    lonxitude = _numero(datos.get('Longitud (WGS84)'))
    if latitude is None or lonxitude is None:
        return None
    g = _gasolineira(datos.get('IDEESS'), datos.get('Rótulo'), datos.get('Dirección'), datos.get('Localidad'),
                     datos.get('Municipio'), datos.get('Horario'), latitude, lonxitude)
    g['prezos'] = {clave: _numero(datos.get(campo)) for clave, _, campo, *_ in COMBUSTIBLES}
    return g


def formata_data(fecha):
    """'18/12/2026 16:20:45' -> '18/12/2026 ás 16:20'."""
    m = re.match(r'^(\d{2}/\d{2}/\d{4}) (\d{1,2}):(\d{2})', fecha or '')
    if not m:
        return fecha
    return f"{m.group(1)} ás {int(m.group(2)):02d}:{m.group(3)}"


def _agora():
    return datetime.now(ZoneInfo('Europe/Madrid')).strftime('%d/%m/%Y %H:%M:%S')


# ---------- Fonte 1: API REST do Ministerio ----------

def _descarga():
    url = f"{URLBASE}/EstacionesTerrestres/FiltroCCAA/{ID_GALIZA}"
    resposta = requests.get(url, timeout=TIMEOUT_SEGUNDOS, headers={**CABECEIRAS, 'Accept': 'application/json'})
    resposta.raise_for_status()
    return resposta.json()


def descarga_rest():
    datos = _descarga()
    gasolineiras = [g for g in (le_gasolineira(d) for d in datos.get('ListaEESSPrecio', [])) if g]
    if not gasolineiras:
        raise ErroDatos('A API REST non devolveu gasolineiras')
    return gasolineiras, datos.get('Fecha') or _agora()


# ---------- Fonte 2: Xeoportal (por provincia e combustible) ----------

def _consulta_xeoportal(id_provincia, id_produto):
    filtro = {
        'tipoEstacion': 'EESS', 'idProvincia': id_provincia, 'idMunicipio': None, 'idProducto': id_produto,
        'rotulo': '', 'eessEconomicas': False, 'conPlanesDescuento': False, 'horarioInicial': '',
        'horarioFinal': '', 'calle': '', 'numero': '', 'codPostal': '', 'tipoVenta': None,
        'tipoServicio': None, 'idOperador': None, 'nombrePlan': '', 'idTipoDestinatario': None,
        'x0': '', 'y0': '', 'x1': '', 'y1': '',
    }
    resposta = requests.post(URL_XEOPORTAL, json=filtro, timeout=TIMEOUT_SEGUNDOS,
                             headers={**CABECEIRAS, 'Accept': 'application/json'})
    resposta.raise_for_status()
    return resposta.json()


def _consulta_xeoportal_con_reintentos(id_provincia, id_produto):
    # O Xeoportal responde 503 a miúdo se se lle fan varias peticións seguidas
    for intento in range(1, XEOPORTAL_INTENTOS + 1):
        try:
            return _consulta_xeoportal(id_provincia, id_produto)
        except (requests.RequestException, ValueError):
            if intento == XEOPORTAL_INTENTOS:
                raise
            time.sleep(XEOPORTAL_ESPERA * intento)


def descarga_xeoportal():
    gasolineiras = {}
    for id_provincia in PROVINCIAS_GALIZA:
        for clave, _, _, id_produto, _ in COMBUSTIBLES:
            datos = _consulta_xeoportal_con_reintentos(id_provincia, id_produto)
            for item in datos.get('estaciones') or []:
                e = item.get('estacion') or {}
                prezo = _numero(item.get('precio'))
                if (e.get('tipoVenta') or '').upper() != 'P' or prezo is None:
                    continue
                latitude = _numero(e.get('coordenadaY_dec'))
                lonxitude = _numero(e.get('coordenadaX_dec'))
                if e.get('id') is None or latitude is None or lonxitude is None:
                    continue
                g = gasolineiras.get(str(e['id']))
                if g is None:
                    g = _gasolineira(e['id'], e.get('rotulo'), e.get('direccion'), e.get('localidad'),
                                     e.get('municipio'), e.get('horario'), latitude, lonxitude)
                    gasolineiras[g['id']] = g
                g['prezos'][clave] = prezo
            time.sleep(1)
    if not gasolineiras:
        raise ErroDatos('O Xeoportal non devolveu gasolineiras')
    return list(gasolineiras.values()), _agora()


# ---------- Fonte 3: datos abertos de preciosgasolina.es (CC BY 4.0) ----------

def _descarga_preciosgasolina():
    resposta = requests.get(URL_PRECIOSGASOLINA, timeout=TIMEOUT_SEGUNDOS, headers=CABECEIRAS)
    resposta.raise_for_status()
    resposta.encoding = 'utf-8'
    return resposta.text


def le_csv_preciosgasolina(texto):
    """Le o CSV de preciosgasolina.es. Devolve (gasolineiras de Galiza, data de actualización)."""
    fecha = None
    linas = []
    for lina in texto.splitlines():
        if lina.startswith('#'):
            m = re.search(r'Actualizado:\s*(\S+)', lina)
            if m:
                try:
                    fecha = datetime.fromisoformat(m.group(1)).astimezone(ZoneInfo('Europe/Madrid'))
                except ValueError:
                    pass
        else:
            linas.append(lina)
    gasolineiras = []
    for r in csv.DictReader(io.StringIO('\n'.join(linas))):
        if r.get('codigo_ine_provincia') not in PROVINCIAS_GALIZA:
            continue
        latitude, lonxitude = _numero(r.get('latitud')), _numero(r.get('longitud'))
        if not r.get('id_ministerio') or latitude is None or lonxitude is None:
            continue
        municipio = r.get('municipio') or ''
        g = _gasolineira(r['id_ministerio'], '', '', municipio, municipio,
                         '24 h' if r.get('abierta_24h') == 'si' else '', latitude, lonxitude)
        # Os nomes e enderezos xa veñen ben escritos: non os pasamos a maiúsculas
        g['nome'] = (r.get('rotulo') or '').strip()
        g['enderezo'] = (r.get('direccion') or '').strip()
        g['prezos'] = {c[0]: _numero(r.get(c[4])) for c in COMBUSTIBLES}
        if any(p is not None for p in g['prezos'].values()):
            gasolineiras.append(g)
    if not gasolineiras:
        raise ErroDatos('preciosgasolina.es non devolveu gasolineiras de Galiza')
    return gasolineiras, (fecha.strftime('%d/%m/%Y %H:%M:%S') if fecha else _agora())


def descarga_preciosgasolina():
    return le_csv_preciosgasolina(_descarga_preciosgasolina())


# ---------- Caché en memoria e en disco ----------

def _procesa(gasolineiras, fecha, fonte):
    concellos = {}
    for g in gasolineiras:
        concellos.setdefault(g['id_concello'], g['concello'])
    lista_concellos = sorted(concellos.items(), key=lambda c: chave_orde(c[1]))
    return {
        'gasolineiras': gasolineiras,
        'concellos': lista_concellos,
        'nomes_concellos': concellos,
        'actualizado': formata_data(fecha),
        'fonte': fonte,
        'url_fonte': URLS_FONTES.get(fonte),
    }


def _garda_disco(gasolineiras, fecha, fonte, descargado):
    try:
        os.makedirs(os.path.dirname(FICHEIRO_CACHE), exist_ok=True)
        temporal = FICHEIRO_CACHE + '.tmp'
        with open(temporal, 'w', encoding='utf-8') as f:
            json.dump({'gasolineiras': gasolineiras, 'fecha': fecha, 'fonte': fonte,
                       'descargado': descargado}, f, ensure_ascii=False)
        os.replace(temporal, FICHEIRO_CACHE)
    except OSError:
        log.exception("Non se puido gardar a caché en %s", FICHEIRO_CACHE)


def _le_disco():
    try:
        with open(FICHEIRO_CACHE, encoding='utf-8') as f:
            d = json.load(f)
        return _procesa(d['gasolineiras'], d['fecha'], d['fonte']), float(d['descargado'])
    except FileNotFoundError:
        return None, 0.0
    except (OSError, ValueError, KeyError, TypeError):
        log.exception("A caché en disco non se puido ler")
        return None, 0.0


def descarga_datos():
    """Proba as fontes en orde: API REST, Xeoportal e preciosgasolina.es."""
    fontes = [
        (FONTE_REST, descarga_rest),
        (FONTE_XEOPORTAL, descarga_xeoportal),
        (FONTE_PRECIOSGASOLINA, descarga_preciosgasolina),
    ]
    for i, (fonte, descarga) in enumerate(fontes):
        try:
            gasolineiras, fecha = descarga()
            return gasolineiras, fecha, fonte
        except Exception:
            if i == len(fontes) - 1:
                raise
            log.warning("Fallou a fonte %s; probando coa seguinte", fonte, exc_info=True)


_cache = {'datos': None, 'caduca': 0.0, 'actualizando': False}
_bloqueo = threading.Lock()


def _actualiza():
    """Descarga os datos e gárdaos. Devolve os datos novos ou lanza ErroDatos."""
    try:
        gasolineiras, fecha, fonte = descarga_datos()
    except Exception as erro:
        log.exception("Non se puideron descargar os datos de ningunha fonte")
        with _bloqueo:
            _cache['caduca'] = time.time() + REINTENTO_SEGUNDOS
            _cache['actualizando'] = False
        raise ErroDatos() from erro
    agora = time.time()
    _garda_disco(gasolineiras, fecha, fonte, agora)
    datos = _procesa(gasolineiras, fecha, fonte)
    with _bloqueo:
        _cache['datos'] = datos
        _cache['caduca'] = agora + CACHE_SEGUNDOS
        _cache['actualizando'] = False
    log.info("Datos actualizados desde %s: %d gasolineiras", fonte, len(gasolineiras))
    return datos


def _actualiza_en_segundo_plano():
    try:
        _actualiza()
    except ErroDatos:
        pass


def inicia_actualizacion():
    """Lanza unha descarga nun fío á parte se non hai outra en marcha. Devolve True se a lanzou."""
    with _bloqueo:
        if _cache['actualizando']:
            return False
        _cache['actualizando'] = True
    threading.Thread(target=_actualiza_en_segundo_plano, daemon=True).start()
    return True


def obter_datos():
    """Devolve os datos de todas as gasolineiras galegas.

    As descargas fanse sempre nun fío á parte, porque o Xeoportal pode tardar minutos.
    Se os datos caducaron, devólvense igualmente mentres se actualizan. Se aínda non hai
    ningún dato (nin en memoria nin en disco), lánzase a descarga e devólvese ErroDatos.
    """
    with _bloqueo:
        if _cache['datos'] is None and _cache['caduca'] == 0.0:
            _cache['datos'], descargado = _le_disco()
            _cache['caduca'] = descargado + CACHE_SEGUNDOS if _cache['datos'] is not None else 0.0
        datos = _cache['datos']
        caducou = time.time() >= _cache['caduca']
    if caducou:
        inicia_actualizacion()
    if datos is None:
        raise ErroDatos()
    return datos


def distancia_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ordena_por_prezo(gasolineiras, combustible):
    """Devolve (lista ordenada co prezo do combustible, número de gasolineiras que non o venden)."""
    con_prezo = []
    for g in gasolineiras:
        prezo = g['prezos'].get(combustible)
        if prezo is not None:
            con_prezo.append({**g, 'prezo': prezo})
    con_prezo.sort(key=lambda g: (g['prezo'], g.get('km', 0)))
    return con_prezo, len(gasolineiras) - len(con_prezo)


def preto_de(gasolineiras, latitude, lonxitude, radio_km):
    resultado = []
    for g in gasolineiras:
        km = distancia_km(latitude, lonxitude, g['latitude'], g['lonxitude'])
        if km <= radio_km:
            resultado.append({**g, 'km': km})
    return resultado


def resumo(lista):
    if not lista:
        return None
    prezos = [g['prezo'] for g in lista]
    minimo, maximo = min(prezos), max(prezos)
    return {
        'minimo': minimo,
        'media': sum(prezos) / len(prezos),
        'maximo': maximo,
        # Aforro ao encher 50 l aquí en lugar de na gasolineira máis cara
        'aforro_50': (maximo - minimo) * 50,
        'mais_barata': lista[0],
        'mais_cara': lista[-1],
    }
