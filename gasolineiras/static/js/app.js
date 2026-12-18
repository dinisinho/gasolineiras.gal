(function () {
  'use strict';

  var form = document.getElementById('busca');
  var principal = document.getElementById('principal');
  if (!form || !principal) return;

  function normaliza(texto) {
    return texto.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  }

  /* ---------- Selector de concellos ---------- */
  var select = document.getElementById('concellos');
  var enviar = form.querySelector('.busca__enviar');
  var etiqueta = form.querySelector('label[for="concellos"]');
  var opcions = Array.prototype.map.call(select.options, function (o) {
    return { valor: o.value, nome: o.textContent, busca: normaliza(o.textContent), opcion: o };
  });

  var caixa = document.createElement('div');
  caixa.className = 'selector';
  var entrada = document.createElement('input');
  entrada.type = 'text';
  entrada.id = 'concello-entrada';
  entrada.className = 'selector__entrada';
  entrada.autocomplete = 'off';
  entrada.setAttribute('role', 'combobox');
  entrada.setAttribute('aria-autocomplete', 'list');
  entrada.setAttribute('aria-expanded', 'false');
  entrada.setAttribute('aria-controls', 'concello-suxestions');
  var suxestions = document.createElement('ul');
  suxestions.id = 'concello-suxestions';
  suxestions.className = 'selector__suxestions';
  suxestions.setAttribute('role', 'listbox');
  suxestions.hidden = true;

  var seleccionadas = opcions.filter(function (o) { return o.opcion.selected; });
  seleccionadas.forEach(function (o) {
    var chip = document.createElement('span');
    chip.className = 'selector__chip';
    chip.appendChild(document.createTextNode(o.nome));
    var quitar = document.createElement('button');
    quitar.type = 'button';
    quitar.setAttribute('aria-label', 'Quitar ' + o.nome);
    quitar.innerHTML = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';
    quitar.addEventListener('click', function () {
      o.opcion.selected = false;
      form.submit();
    });
    chip.appendChild(quitar);
    caixa.appendChild(chip);
  });
  entrada.placeholder = seleccionadas.length ? 'Engadir outro…' : 'Escribe o nome dun concello';
  caixa.appendChild(entrada);
  caixa.appendChild(suxestions);
  select.hidden = true;
  enviar.hidden = true;
  select.parentNode.insertBefore(caixa, select);
  etiqueta.htmlFor = entrada.id;

  var activa = -1;
  var atopadas = [];

  function pecha() {
    suxestions.hidden = true;
    entrada.setAttribute('aria-expanded', 'false');
    entrada.removeAttribute('aria-activedescendant');
    activa = -1;
  }

  function marca(indice) {
    var items = suxestions.querySelectorAll('[role="option"]');
    activa = indice;
    Array.prototype.forEach.call(items, function (li, i) {
      li.setAttribute('aria-selected', i === indice ? 'true' : 'false');
      if (i === indice) {
        entrada.setAttribute('aria-activedescendant', li.id);
        li.scrollIntoView({ block: 'nearest' });
      }
    });
  }

  function escolle(o) {
    o.opcion.selected = true;
    form.submit();
  }

  function amosa() {
    var texto = normaliza(entrada.value.trim());
    if (!texto) { pecha(); return; }
    var comezan = [], conten = [];
    opcions.forEach(function (o) {
      if (o.opcion.selected) return;
      var sen_artigo = o.busca.replace(/^(a|o|as|os) /, '');
      if (o.busca.indexOf(texto) === 0 || sen_artigo.indexOf(texto) === 0) comezan.push(o);
      else if (o.busca.indexOf(texto) !== -1) conten.push(o);
    });
    atopadas = comezan.concat(conten).slice(0, 8);
    suxestions.innerHTML = '';
    if (!atopadas.length) {
      var nada = document.createElement('li');
      nada.className = 'sen-resultados';
      nada.textContent = 'Non hai gasolineiras nese concello';
      suxestions.appendChild(nada);
    }
    atopadas.forEach(function (o, i) {
      var li = document.createElement('li');
      li.id = 'concello-op-' + i;
      li.setAttribute('role', 'option');
      li.textContent = o.nome;
      li.addEventListener('mousedown', function (e) { e.preventDefault(); escolle(o); });
      suxestions.appendChild(li);
    });
    suxestions.hidden = false;
    entrada.setAttribute('aria-expanded', 'true');
    marca(atopadas.length ? 0 : -1);
  }

  entrada.addEventListener('input', amosa);
  entrada.addEventListener('blur', pecha);
  entrada.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowDown' && atopadas.length) {
      e.preventDefault();
      if (suxestions.hidden) amosa();
      marca((activa + 1) % atopadas.length);
    } else if (e.key === 'ArrowUp' && atopadas.length) {
      e.preventDefault();
      marca((activa - 1 + atopadas.length) % atopadas.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (activa >= 0 && atopadas[activa]) escolle(atopadas[activa]);
    } else if (e.key === 'Escape') {
      pecha();
    } else if (e.key === 'Backspace' && !entrada.value && seleccionadas.length) {
      seleccionadas[seleccionadas.length - 1].opcion.selected = false;
      form.submit();
    }
  });

  /* ---------- Preto de min ---------- */
  var preto = document.getElementById('preto');
  var estado = document.getElementById('estado-posicion');
  if (preto && 'geolocation' in navigator) {
    preto.hidden = false;
    preto.addEventListener('click', function () {
      estado.textContent = 'Buscando a túa posición…';
      preto.disabled = true;
      navigator.geolocation.getCurrentPosition(function (pos) {
        var combustible = form.querySelector('input[name="combustible"]').value;
        window.location.href = form.getAttribute('action') + '?lat=' + pos.coords.latitude.toFixed(5) +
          '&lon=' + pos.coords.longitude.toFixed(5) + '&combustible=' + encodeURIComponent(combustible);
      }, function (erro) {
        preto.disabled = false;
        estado.textContent = erro.code === 1
          ? 'Non temos permiso para ver a túa posición. Actívao no navegador ou busca por concello.'
          : 'Non foi posible saber onde estás. Proba de novo ou busca por concello.';
      }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 300000 });
    });
  }

  /* ---------- Compartir ---------- */
  var compartir = document.getElementById('compartir');
  if (compartir && (navigator.share || (navigator.clipboard && window.isSecureContext))) {
    compartir.hidden = false;
    compartir.addEventListener('click', function () {
      if (navigator.share) {
        navigator.share({ title: document.title, url: window.location.href }).catch(function () {});
      } else {
        navigator.clipboard.writeText(window.location.href).then(function () {
          compartir.textContent = 'Ligazón copiada';
          setTimeout(function () { compartir.textContent = 'Compartir'; }, 2500);
        });
      }
    });
  }

  /* ---------- Mapa ---------- */
  var datos = JSON.parse(document.getElementById('datos-mapa').textContent);
  var mapa = null;
  var limites = null;

  function iniciaMapa() {
    if (mapa || typeof L === 'undefined') return;
    mapa = L.map('mapa', { zoomControl: true });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(mapa);

    var puntos = [];
    datos.gasolineiras.forEach(function (g) {
      var barata = g.n === 1;
      var icona = L.divIcon({
        className: 'pin-icona',
        iconSize: null,
        html: '<div class="pin' + (barata ? ' pin--barata' : '') + '"><span class="pin__etiqueta"><span class="pin__numero">' +
          g.n + '</span>' + g.prezo + '</span><span class="pin__punta"></span></div>'
      });
      var marcador = L.marker([g.lat, g.lon], {
        icon: icona,
        zIndexOffset: (100 - g.n) * 1000,
        title: g.n + '. ' + g.nome + ', ' + g.prezo + ' €/l',
        alt: g.nome
      }).addTo(mapa);
      marcador.bindPopup(function () { return popup(g); });
      puntos.push([g.lat, g.lon]);
    });

    if (datos.posicion) {
      L.marker([datos.posicion.lat, datos.posicion.lon], {
        icon: L.divIcon({ className: 'pin-icona', iconSize: [16, 16], html: '<div class="eu"></div>' }),
        title: 'Estás aquí',
        zIndexOffset: 200000
      }).addTo(mapa);
      puntos.push([datos.posicion.lat, datos.posicion.lon]);
    }

    if (puntos.length) {
      limites = L.latLngBounds(puntos);
      mapa.fitBounds(limites, { padding: [48, 48], maxZoom: 15 });
    } else {
      mapa.setView([42.75, -8.0], 8);
    }
  }

  function popup(g) {
    var div = document.createElement('div');
    var nome = document.createElement('strong');
    nome.textContent = g.nome;
    var enderezo = document.createElement('span');
    enderezo.textContent = g.enderezo + ' · ' + g.prezo + ' €/l';
    var ver = document.createElement('a');
    ver.href = '#g-' + g.n;
    ver.className = 'popup-ligazon';
    ver.textContent = 'Ver na lista';
    ver.addEventListener('click', function (e) {
      e.preventDefault();
      cambiaVista('lista');
      var tarxeta = document.getElementById('g-' + g.n);
      if (tarxeta) {
        tarxeta.scrollIntoView({ block: 'center' });
        tarxeta.classList.add('tarxeta--destacada');
        setTimeout(function () { tarxeta.classList.remove('tarxeta--destacada'); }, 2000);
      }
    });
    div.appendChild(nome);
    div.appendChild(enderezo);
    div.appendChild(document.createElement('br'));
    div.appendChild(ver);
    return div;
  }

  var botonsVista = document.querySelectorAll('.vista button');
  function cambiaVista(vista) {
    principal.setAttribute('data-vista', vista);
    Array.prototype.forEach.call(botonsVista, function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-vista') === vista ? 'true' : 'false');
    });
    if (vista === 'mapa') {
      iniciaMapa();
      if (mapa) {
        mapa.invalidateSize();
        if (limites) mapa.fitBounds(limites, { padding: [48, 48], maxZoom: 15 });
      }
    }
  }
  Array.prototype.forEach.call(botonsVista, function (b) {
    b.addEventListener('click', function () { cambiaVista(b.getAttribute('data-vista')); });
  });

  var escritorio = window.matchMedia('(min-width: 960px)');
  if (escritorio.matches) iniciaMapa();
  escritorio.addEventListener('change', function (e) {
    if (e.matches) {
      iniciaMapa();
      if (mapa) mapa.invalidateSize();
    }
  });
})();
