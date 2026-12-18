# gasolineiras.gal
Web feita con Flask que mostra os prezos dos combustíbeis nas gasolineiras galegas e axuda a atopar a máis barata, por concellos ou preto de onde estás.

### Requirimentos

[requirements.txt](requirements.txt)

### Executar en local

```
pip install -r requirements.txt
DEBUG=true python gasolineiras/gasolineiras.py
```

Variables de contorno opcionais:

- `DEBUG=true`: servidor de desenvolvemento de Flask (sen el úsase waitress).
- `AVISO_DOAZON=true`: amosa o aviso de doazóns destacado enriba dos resultados.
- `TEXTO_DOAZON`: texto do aviso destacado de doazóns (só se usa con `AVISO_DOAZON=true`).
- `HORAS_ENTRE_DESCARGAS`: horas entre descargas dos datos (por defecto 6, é dicir, catro veces ao día).

### Probas

```
pip install pytest
python -m pytest tests
```

### API REST do Ministerio para a Transición Ecolóxica e o Reto Demográfico
Utiliza a API do ministerio para obter os datos. Descárganse todas as gasolineiras de Galiza cada 6 horas (configurable con `HORAS_ENTRE_DESCARGAS`), nun fío á parte. Se a API REST falla, úsase a API interna do [Xeoportal de gasolineiras](https://geoportalgasolineras.es/) (por provincia e combustible) e, se tamén falla, os [datos abertos de preciosgasolina.es](https://preciosgasolina.es/datos/) (CC BY 4.0, actualizados dúas veces ao día). A última descarga boa gárdase en `datos/cache.json` (ou no ficheiro que indique `FICHEIRO_CACHE`), así que a web segue amosando prezos aínda que fallen as dúas fontes. https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/help

O mapa usa [Leaflet](https://leafletjs.com/) e as teselas de [OpenStreetMap](https://www.openstreetmap.org/copyright).
