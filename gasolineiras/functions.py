import logging
import math
import re
import threading
import time
import unicodedata

import requests

log = logging.getLogger(__name__)

URLBASE = 'https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes'
ID_GALIZA = '12'
CACHE_SEGUNDOS = 30 * 60
REINTENTO_SEGUNDOS = 2 * 60
TIMEOUT_SEGUNDOS = 30

# (clave na URL, nome que se amosa, campo da API)
COMBUSTIBLES = [
    ('gasoleo_a', 'Gasóleo A', 'Precio Gasoleo A'),
    ('gasolina_95', 'Gasolina 95', 'Precio Gasolina 95 E5'),
    ('gasolina_98', 'Gasolina 98', 'Precio Gasolina 98 E5'),
    ('gasoleo_premium', 'Gasóleo Premium', 'Precio Gasoleo Premium'),
    ('gasoleo_b', 'Gasóleo B', 'Precio Gasoleo B'),
]
NOMES_COMBUSTIBLES = {clave: nome for clave, nome, _ in COMBUSTIBLES}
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


def _numero(valor):
    valor = (valor or '').strip().replace(',', '.')
    try:
        return float(valor)
    except ValueError:
        return None


def le_gasolineira(datos):
    """Converte un rexistro da API nun dicionario propio. Devolve None se non vende ao público."""
    if (datos.get('Tipo Venta') or '').upper() != 'P':
        return None
    latitude = _numero(datos.get('Latitud'))
    lonxitude = _numero(datos.get('Longitud (WGS84)'))
    if latitude is None or lonxitude is None:
        return None
    rotulo = (datos.get('Rótulo') or '').strip()
    return {
        'id': datos.get('IDEESS'),
        'nome': capitaliza(rotulo) if rotulo.isupper() and len(rotulo) > 3 else rotulo,
        'enderezo': capitaliza(galeguiza((datos.get('Dirección') or '').upper())),
        'localidade': capitaliza(galeguiza((datos.get('Localidad') or '').upper())),
        'id_concello': datos.get('IDMunicipio'),
        'concello': nome_concello(datos.get('Municipio') or ''),
        'horario': (datos.get('Horario') or '').strip(),
        'latitude': latitude,
        'lonxitude': lonxitude,
        'prezos': {clave: _numero(datos.get(campo)) for clave, _, campo in COMBUSTIBLES},
    }


def _descarga():
    url = f"{URLBASE}/EstacionesTerrestres/FiltroCCAA/{ID_GALIZA}"
    resposta = requests.get(url, timeout=TIMEOUT_SEGUNDOS, headers={'Accept': 'application/json'})
    resposta.raise_for_status()
    return resposta.json()


def _procesa(datos):
    gasolineiras = [g for g in (le_gasolineira(d) for d in datos.get('ListaEESSPrecio', [])) if g]
    concellos = {}
    for g in gasolineiras:
        concellos.setdefault(g['id_concello'], g['concello'])
    lista_concellos = sorted(concellos.items(), key=lambda c: chave_orde(c[1]))
    return {
        'gasolineiras': gasolineiras,
        'concellos': lista_concellos,
        'nomes_concellos': concellos,
        'actualizado': formata_data(datos.get('Fecha', '')),
    }


def formata_data(fecha):
    """'18/12/2026 16:20:45' -> '18/12/2026 ás 16:20'."""
    m = re.match(r'^(\d{2}/\d{2}/\d{4}) (\d{1,2}):(\d{2})', fecha or '')
    if not m:
        return fecha
    return f"{m.group(1)} ás {int(m.group(2)):02d}:{m.group(3)}"


_cache = {'datos': None, 'caduca': 0.0}
_bloqueo = threading.Lock()


def obter_datos():
    """Devolve os datos de todas as gasolineiras galegas, gardados en caché uns minutos."""
    with _bloqueo:
        agora = time.monotonic()
        if _cache['datos'] is not None and agora < _cache['caduca']:
            return _cache['datos']
        try:
            _cache['datos'] = _procesa(_descarga())
            _cache['caduca'] = agora + CACHE_SEGUNDOS
        except Exception:
            log.exception("Non se puideron descargar os datos do Ministerio")
            if _cache['datos'] is None:
                raise ErroDatos()
            # Mantemos os datos vellos e volvemos tentalo axiña
            _cache['caduca'] = agora + REINTENTO_SEGUNDOS
        return _cache['datos']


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
        'aforro_50': (maximo - minimo) * 50,
        'mais_barata': lista[0],
    }
