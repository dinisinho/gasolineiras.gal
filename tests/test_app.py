import json
import os
import sys

import pytest
import requests

DIR = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(DIR, '..', 'gasolineiras'))

import functions  # noqa: E402
import gasolineiras  # noqa: E402


def le(nome):
    with open(os.path.join(DIR, nome), encoding='utf-8') as f:
        return json.load(f)


def falla(*_args, **_kwargs):
    raise requests.ConnectionError('sen rede')


@pytest.fixture(autouse=True)
def datos_exemplo(monkeypatch, tmp_path):
    monkeypatch.setattr(functions, 'FICHEIRO_CACHE', str(tmp_path / 'cache.json'))
    monkeypatch.setattr(functions, '_cache', {'datos': None, 'caduca': 0.0, 'actualizando': False})
    monkeypatch.setattr(functions, 'XEOPORTAL_ESPERA', 0)
    monkeypatch.setattr(functions.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(functions, '_descarga', lambda: le('datos_exemplo.json'))
    monkeypatch.setattr(functions, '_consulta_xeoportal', falla)
    monkeypatch.setattr(functions, '_descarga_preciosgasolina', falla)


@pytest.fixture
def cliente():
    functions._actualiza()
    gasolineiras.app.config['TESTING'] = True
    return gasolineiras.app.test_client()


def test_formato_textos():
    assert functions.nome_concello('CORUÑA (A)') == 'A Coruña'
    assert functions.capitaliza(functions.galeguiza('CALLE RONDA DE LA MURALLA, 45')) == 'Rúa Ronda da Muralla, 45'
    assert functions.capitaliza('CARRETERA N-540 KM 2') == 'Carretera N-540 km 2'
    assert functions.formata_data('18/12/2026 16:20:45') == '18/12/2026 ás 16:20'
    assert functions.slug('Santiago de Compostela') == 'santiago-de-compostela'
    assert functions.slug('A Coruña') == 'a-coruna'


def test_so_venda_ao_publico():
    datos = functions._actualiza()
    ids = {g['id'] for g in datos['gasolineiras']}
    assert '9' not in ids  # venda restrinxida
    assert [nome for _, nome in datos['concellos']] == ['A Coruña', 'Lugo', 'Santiago de Compostela']
    assert datos['fonte'] == functions.FONTE_REST


def test_ordena_e_descarta_sen_combustible():
    datos = functions._actualiza()
    lugo = [g for g in datos['gasolineiras'] if g['id_concello'] == 'lugo']
    lista, sen = functions.ordena_por_prezo(lugo, 'gasolina_98')
    assert [g['prezo'] for g in lista] == sorted(g['prezo'] for g in lista)
    assert sen == 3


def test_xeoportal_se_falla_a_api_rest(monkeypatch):
    monkeypatch.setattr(functions, '_descarga', falla)
    monkeypatch.setattr(functions, '_consulta_xeoportal', lambda _p, _c: le('xeoportal_exemplo.json'))
    datos = functions._actualiza()
    assert datos['fonte'] == functions.FONTE_XEOPORTAL
    assert len(datos['gasolineiras']) == 3
    g = datos['gasolineiras'][0]
    assert g['nome'] == 'Confort Auto'
    assert g['concello'] == 'Lugo' and g['id_concello'] == 'lugo'
    assert g['prezos']['gasoleo_a'] == 1.589
    assert g['latitude'] == pytest.approx(43.045472)


def test_xeoportal_reintenta_tras_503(monkeypatch):
    monkeypatch.setattr(functions, '_descarga', falla)
    chamadas = {'n': 0}

    def a_veces(_p, _c):
        chamadas['n'] += 1
        if chamadas['n'] % 2:
            raise requests.HTTPError('503')
        return le('xeoportal_exemplo.json')
    monkeypatch.setattr(functions, '_consulta_xeoportal', a_veces)
    datos = functions._actualiza()
    assert datos['fonte'] == functions.FONTE_XEOPORTAL
    assert chamadas['n'] == 40  # 4 provincias x 5 combustibles, cada unha falla unha vez


def le_texto(nome):
    with open(os.path.join(DIR, nome), encoding='utf-8') as f:
        return f.read()


def test_preciosgasolina_se_fallan_as_outras(monkeypatch):
    monkeypatch.setattr(functions, '_descarga', falla)
    monkeypatch.setattr(functions, '_descarga_preciosgasolina', lambda: le_texto('preciosgasolina_exemplo.csv'))
    datos = functions._actualiza()
    assert datos['fonte'] == functions.FONTE_PRECIOSGASOLINA
    assert datos['url_fonte'] == 'https://preciosgasolina.es/datos/'
    assert datos['actualizado'] == '18/12/2026 ás 08:10'
    assert len(datos['gasolineiras']) == 3  # só as de Galiza
    g = datos['gasolineiras'][0]
    assert g['nome'] == 'Gv Oil' and g['concello'] == 'Teo' and g['id_concello'] == 'teo'
    assert g['enderezo'] == 'Carretera C-541 km. 6'
    assert g['prezos']['gasoleo_a'] == 1.429


def test_pe_con_ligazon_a_preciosgasolina(monkeypatch):
    monkeypatch.setattr(functions, '_descarga', falla)
    monkeypatch.setattr(functions, '_descarga_preciosgasolina', lambda: le_texto('preciosgasolina_exemplo.csv'))
    functions._actualiza()
    html = gasolineiras.app.test_client().get('/').get_data(as_text=True)
    assert '<a href="https://preciosgasolina.es/datos/"' in html
    assert 'Gasolina hoy (preciosgasolina.es)' in html


def test_usa_a_cache_do_disco_se_fallan_todas_as_fontes(monkeypatch):
    functions._actualiza()
    monkeypatch.setattr(functions, '_cache', {'datos': None, 'caduca': 0.0, 'actualizando': False})
    monkeypatch.setattr(functions, '_descarga', falla)
    datos = functions.obter_datos()
    assert len(datos['gasolineiras']) == 11


def test_portada(cliente):
    r = cliente.get('/')
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'lang="gl"' in html
    assert 'en toda Galiza' in html
    assert 'Plenoil' in html
    assert 'Fonte destes prezos: API REST do Ministerio' in html


def test_busca_por_concello(cliente):
    r = cliente.get('/?c=lugo&combustible=gasolina_98')
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert 'Gasolina 98 máis barato en Lugo' in html
    assert '1,599' in html
    assert '3 gasolineiras non venden Gasolina 98' in html
    assert 'Alcampo' not in html


def test_varios_concellos(cliente):
    html = cliente.get('/?c=lugo&c=santiago-de-compostela').get_data(as_text=True)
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


def test_sen_datos_amosa_erro(monkeypatch):
    monkeypatch.setattr(functions, '_descarga', falla)
    monkeypatch.setattr(functions, 'inicia_actualizacion', lambda: True)
    gasolineiras.app.config['TESTING'] = True
    r = gasolineiras.app.test_client().get('/')
    assert r.status_code == 503
    assert 'Volve tentalo' in r.get_data(as_text=True)


def test_sobre(cliente):
    assert cliente.get('/sobre/').status_code == 200


def test_frecuencia(cliente):
    assert gasolineiras.texto_frecuencia(6) == 'cada 6 horas'
    assert gasolineiras.texto_frecuencia(0.5) == 'cada 30 minutos'
    assert functions.CACHE_SEGUNDOS == 6 * 3600
    assert 'actualizados cada 6 horas' in cliente.get('/').get_data(as_text=True)


def test_texto_doazon_so_no_aviso(cliente, monkeypatch):
    monkeypatch.setenv('TEXTO_DOAZON', 'Texto especial do aniversario')
    monkeypatch.setenv('AVISO_DOAZON', 'false')
    html = cliente.get('/').get_data(as_text=True)
    assert 'Texto especial do aniversario' not in html
    assert gasolineiras.TEXTO_DOAZON_DEFECTO in html
    monkeypatch.setenv('AVISO_DOAZON', 'true')
    html = cliente.get('/').get_data(as_text=True)
    assert 'Texto especial do aniversario' in html
    assert 'class="aviso"' in html


def test_aforro_fronte_a_mais_cara(cliente):
    # Gasóleo A en Lugo: máis barata 1,349 e máis cara 1,479 -> (1,479 - 1,349) x 50 = 6,50 €
    html = cliente.get('/?c=lugo').get_data(as_text=True)
    assert 'aforras <strong class="resumo__aforro num">6,50 €</strong> fronte á máis cara' in html
    assert '1,479</span> €/l' in html
    assert 'Shell (Lugo)' in html


def test_portada_resumo_de_toda_galiza(cliente, monkeypatch):
    # A lista só amosa as N máis baratas, pero o resumo usa todas as de Galiza
    monkeypatch.setattr(gasolineiras, 'MAX_GALIZA', 2)
    html = cliente.get('/').get_data(as_text=True)
    assert 'Media de Galiza' in html and 'Máis cara de Galiza' in html
    assert '1,479</span> €/l' in html  # Shell Lugo, a máis cara das 11
    assert 'Shell (Lugo)' in html


def test_diferenza_en_50_litros(cliente):
    # Gasóleo A en Lugo: Petroprix 1,355 fronte a 1,349 -> +0,6 cént. e +0,30 € en 50 l
    html = cliente.get('/?c=lugo').get_data(as_text=True)
    assert '+0,6 cént.' in html
    assert '+0,30 € en 50 l' in html
    assert '+6,50 € en 50 l' in html  # Shell, a máis cara


def test_media_de_galiza_en_calquera_busca(cliente):
    # Nas buscas por concello amósase tamén a media de todas as gasolineiras de Galiza
    datos = functions.obter_datos()
    todas, _ = functions.ordena_por_prezo(datos['gasolineiras'], functions.COMBUSTIBLE_DEFECTO)
    media = gasolineiras.filtro_prezo(functions.resumo(todas)['media'])
    html = cliente.get('/?c=lugo').get_data(as_text=True)
    assert 'Media aquí' in html
    assert f'<dt>Media de Galiza</dt>\n          <dd><span class="num">{media}</span>' in html
