import json
import os
import sys

import pytest

DIR = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(DIR, '..', 'gasolineiras'))

import functions  # noqa: E402
import gasolineiras  # noqa: E402


@pytest.fixture(autouse=True)
def datos_exemplo(monkeypatch):
    with open(os.path.join(DIR, 'datos_exemplo.json'), encoding='utf-8') as f:
        datos = json.load(f)
    monkeypatch.setattr(functions, '_descarga', lambda: datos)
    monkeypatch.setattr(functions, '_cache', {'datos': None, 'caduca': 0.0})


@pytest.fixture
def cliente():
    gasolineiras.app.config['TESTING'] = True
    return gasolineiras.app.test_client()


def test_formato_textos():
    assert functions.nome_concello('CORUÑA (A)') == 'A Coruña'
    assert functions.capitaliza(functions.galeguiza('CALLE RONDA DE LA MURALLA, 45')) == 'Rúa Ronda da Muralla, 45'
    assert functions.capitaliza('CARRETERA N-540 KM 2') == 'Carretera N-540 km 2'
    assert functions.formata_data('18/12/2026 16:20:45') == '18/12/2026 ás 16:20'


def test_so_venda_ao_publico():
    datos = functions.obter_datos()
    ids = {g['id'] for g in datos['gasolineiras']}
    assert '9' not in ids  # venda restrinxida
    assert [nome for _, nome in datos['concellos']] == ['A Coruña', 'Lugo', 'Santiago de Compostela']


def test_ordena_e_descarta_sen_combustible():
    datos = functions.obter_datos()
    lugo = [g for g in datos['gasolineiras'] if g['id_concello'] == '5000']
    lista, sen = functions.ordena_por_prezo(lugo, 'gasolina_98')
    assert [g['prezo'] for g in lista] == sorted(g['prezo'] for g in lista)
    assert sen == 3


def test_portada(cliente):
    r = cliente.get('/')
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'lang="gl"' in html
    assert 'en toda Galiza' in html
    assert 'Plenoil' in html


def test_busca_por_concello(cliente):
    r = cliente.get('/?c=5000&combustible=gasolina_98')
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert 'Gasolina 98 máis barato en Lugo' in html
    assert '1,599' in html
    assert '3 gasolineiras non venden Gasolina 98' in html
    assert 'Alcampo' not in html


def test_varios_concellos(cliente):
    html = cliente.get('/?c=5000&c=5002').get_data(as_text=True)
    assert 'en Lugo e Santiago de Compostela' in html


def test_preto_de_min(cliente):
    html = cliente.get('/?lat=42.874&lon=-8.546').get_data(as_text=True)
    assert 'preto de ti' in html
    assert 'Alcampo' in html
    assert 'Plenoil' not in html


def test_parametros_incorrectos(cliente):
    r = cliente.get('/?c=xxx&combustible=nada&lat=abc')
    assert r.status_code == 200
    assert 'en toda Galiza' in r.get_data(as_text=True)


def test_erro_api(cliente, monkeypatch):
    def falla():
        raise RuntimeError('sen rede')
    monkeypatch.setattr(functions, '_descarga', falla)
    r = cliente.get('/')
    assert r.status_code == 503
    assert 'non responde' in r.get_data(as_text=True)


def test_sobre(cliente):
    assert cliente.get('/sobre/').status_code == 200
