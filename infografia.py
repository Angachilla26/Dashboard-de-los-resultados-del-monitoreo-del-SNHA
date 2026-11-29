"""
Infografía mensual por sitio (diseño v8) para el dashboard de la Red de Monitoreo.

Se actualiza sola con las planillas: toma el último muestreo de cada tipo según el
"Mes equivalente" / "Año equivalente" y lo compara con el muestreo anterior.
No define umbrales propios: usa clasificar(), clase_indice(), estado_rango(), posicion(),
CLASES, GRUPOS, NIVELES_ECOLI, etc. desde app.py, que se pasa como `a`.

Uso desde app.py:
    import infografia
    from types import SimpleNamespace
    infografia.abrir(sitio, SimpleNamespace(**globals()))
"""
import base64
import os
from datetime import date
from functools import lru_cache

import pandas as pd
import streamlit as st

CARPETA_IMG = "img_infografia"

# Dirección pública del dashboard. Cuando lo publiques en Streamlit Community Cloud,
# pégala aquí y aparecerá un código QR en el pie. Vacío = sin QR.
URL_DASHBOARD = "https://dashboard-de-humedales.streamlit.app/"

# Rangos óptimos: los mismos números que app.py usa en "Detalle por sitio".
RANGO_PH = (6.5, 8.5)
RANGO_OXIGENO = (4, 11)

# ---------- TEXTOS IGUALES PARA TODOS LOS SITIOS ----------
SNHA_TITULO = "Santuario de la Naturaleza Humedales de Angachilla"
SNHA_TEXTO = (
    "El Santuario de la Naturaleza Humedales de Angachilla se ubica en Valdivia, región de "
    "Los Ríos, Chile. Protege 2.025 hectáreas de una amplia red de humedales urbanos "
    "conectados al río Angachilla. Es un refugio de naturaleza y biodiversidad en medio de "
    "la ciudad, que entrega diversos beneficios a sus habitantes, como el control de "
    "inundaciones y oportunidades para la recreación. Fue creado el 2022 luego de una larga "
    "historia de defensa y protección ciudadana.")
FUENTE = ("Red de Monitoreo Comunitario del Santuario de la Naturaleza Humedales de "
          "Angachilla. Mediciones realizadas por voluntarios con kits.")
# Gota de la caja "¿Qué significa E. coli?" según el nivel (clasificar() de app.py)
GOTA_ECOLI = {"Bueno": "gota_ecoli_bueno.png", "Moderado": "gota_ecoli_moderado.png",
              "Malo": "gota_ecoli_malo.png"}
TEXTO_ECOLI = ("Bacteria que llega con desechos de animales, mascotas o aguas servidas. "
               "<b>Sobre 1.000 colonias</b>, el agua es peligrosa para el contacto humano.")
DESC_GRUPO = {
    1: "Necesitan agua limpia",
    2: "Aguantan algo de contaminación",
    3: "Viven con más contaminación",
}

# ---------- CONTENIDO IGUAL PARA TODOS LOS SITIOS ----------
# Flora, fauna y el pez del recuadro de oxígeno aparecen en la infografía de cada sitio.
# Las imágenes van en la carpeta img_infografia/.
PEZ_OXIGENO = ("el bagrecito (<i>Trichomycterus areolatus</i>)", "bagrecito.png")
FLORA_LOCAL = [
    ("Sauce", "sauce.png", "Árbol de ribera. Da sombra y refugio a aves e insectos."),
    ("Totora", "totora.png", "Junco de la orilla. Filtra el agua y da nido a las aves."),
    ("Luchecillo", "luchecillo.png", "Planta sumergida. Oxigena el agua."),
]
VECINOS = [
    ("brachygalaxias.png",
     "Hogar del <i>Brachygalaxias bullocki</i>, un pequeño pez nativo de pocos centímetros."),
    ("rana_grande_chilena.png",
     "Atento a la rana grande chilena (<i>Calyptocephalella gayi</i>)."),
    ("bandurria.png",
     "Atento a la bandurria (<i>Theristicus melanopis</i>), que busca insectos en suelos húmedos."),
]

# ---------- LO QUE CAMBIA EN CADA SITIO ----------
# La clave (izquierda) debe ser igual al nombre del sitio en app.py.
#   "nombre":    cómo se muestra en el título
#   "subtitulo": texto antes de "Resumen del último monitoreo" (ej. "Punto SNHA 2"); "" = nada
#   "contexto":  texto del recuadro verde "¿Cómo leer estos resultados?"; "" = sin recuadro
SITIOS_INFO = {
    "Catrico": {
        "nombre": "Parque Catrico",
        "contexto": (
            "Catrico es un sitio de aguas quietas y fondo de fango. En este tipo de "
            "ambientes es común que el oxígeno sea bajo y que haya menos organismos "
            "sensibles que en un río. Por eso es más útil comparar cada mes con la "
            "historia de este mismo sitio."),
    },
    "Krahmer": {
        "nombre": "Krahmer",
        "contexto": (
            "Krahmer es un sitio de aguas quietas y poco profundas, a la sombra de"
            "árboles y cubierto por pequeñas plantas flotantes. En este tipo de ambientes"
            "es común que el agua sea levemente ácida. Por eso es más útil comparar cada"
            "mes con la historia de este mismo sitio."),
    },
    "La Punta": {
        "nombre": "La Punta",
        "contexto": (
            "La Punta es un sitio de aguas quietas y fondo de fango con mucha materia"
            "orgánica. En este tipo de ambientes es común que el oxígeno sea bajo y que"
            "haya menos organismos sensibles. Por eso es más útil comparar cada mes con"
            "la historiade este mismo sitio."),
    },
    "Los Conquistadores": {
        "nombre": "Los Conquistadores",
        "contexto": (
            "Los Conquistadores es un sitio pequeño que recibe una bajada de aguas"
            "lluvia de la ciudad. Después de lluvias fuertes, el E. coli puede subir"
            "mucho porque el agua lluvia arrastra contaminación. Aun así, aquí viven"
            "puyes, pequeños peces nativos."),
    },
    "Rio Angachilla": {
        "nombre": "Río Angachilla",
        "contexto": (
            "El río Angachilla es un río de aguas abiertas, con orillas de totora y juncos, "
            "que sube y baja con las mareas. En verano, la marea puede traer agua levemente "
            "salada. Gracias al movimiento constante del agua, el oxígeno suele mantenerse "
            "alto. Por eso es más útil comparar cada mes con la historia de este mismo sitio."),
    },
    "Piedra Blanca": {
        "nombre": "Piedra Blanca",
        "contexto": (
            "Piedra Blanca es un tramo de río de aguas tranquilas, con orillas de arena y "
            "fango y rodeado de árboles, que también recibe la influencia de las mareas. Aquí "
            "el oxígeno suele ser alto y el <i>E. coli</i> casi siempre está en nivel bueno, "
            "salvo después de lluvias intensas."),
    },
    "Catrico Pedro Montt": {
        "nombre": "Catrico Pedro Montt",
        "contexto": (
            "Catrico Pedro Montt es un pequeño cuerpo de agua rodeado de pasto, totora y "
            "plantas acuáticas, junto a una estructura de concreto. En este sitio solo se mide "
            "<i>E. coli</i>. Sus valores suelen ser altos y cambian mucho de un mes a otro, por "
            "lo que se recomienda evitar el contacto con el agua."),
        "solo_ecoli": True,}  # las demás tarjetas dicen "No se mide"
    }
# ---------- ESTILO (colores del dashboard) ----------
TINTA = "#1B2A33"
GRIS = "#4A5B63"

CSS = """
.ig{font-family:'Nunito',sans-serif;color:#1B2A33;background:#fff;}
.ig .titulo{font-family:'Baloo 2',sans-serif;}
.ig-banda{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;
 background:#fff;border-bottom:2px solid #E3EFE6;padding:4px 4px 14px;margin-bottom:16px;}
.ig-marca{display:flex;align-items:center;gap:18px;}
.ig-divisor{width:1.5px;align-self:stretch;background:#DDE6DE;}
.ig-h1{margin:0;font-family:'Baloo 2',sans-serif;font-size:40px;line-height:1;font-weight:800;color:#1B2A33;}
.ig-sub{font-size:12.5px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#21613B;margin-top:6px;}
.ig-periodo{background:#E3EFE6;border-radius:14px;padding:8px 18px;text-align:center;}
.ig-periodo .l{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#21613B;}
.ig-periodo .v{font-family:'Baloo 2',sans-serif;font-size:22px;font-weight:700;line-height:1.15;}
.ig-suave{background:#EFF6F0;border:1px solid #D3E6D7;border-radius:16px;padding:12px 18px;}
.ig-snha{margin-bottom:14px;}
.ig-snha .t{font-family:'Baloo 2',sans-serif;font-size:18px;font-weight:700;color:#21613B;margin-bottom:3px;}
.ig-texto{font-size:13.5px;line-height:1.5;color:#3A4D55;}
.ig-resumen{background:#FFF8E8;border-left:5px solid #E0A030;border-radius:10px;padding:9px 14px;
 font-size:14px;line-height:1.45;margin-bottom:12px;}
.ig-cards{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:14px;}
.ig-card{background:#fff;border:1px solid #DDE6DE;border-radius:14px;padding:10px 13px 12px;
 display:flex;flex-direction:column;}
.ig-card-top{display:flex;justify-content:space-between;align-items:flex-start;gap:4px;}
.ig-card-t{font-size:13.5px;font-weight:700;color:#3A4D55;line-height:1.2;}
.ig-mes{font-size:10px;font-weight:800;letter-spacing:.05em;color:#4A5B63;background:#F1F5F1;
 border-radius:6px;padding:2px 6px;}
.ig-valor{font-family:'Baloo 2',sans-serif;font-size:36px;font-weight:800;line-height:1.1;margin-top:4px;}
.ig-unidad{font-family:'Nunito',sans-serif;font-size:13px;font-weight:700;margin-left:4px;color:#4A5B63;}
.ig-rango{font-size:12px;color:#4A5B63;line-height:1.3;}
.ig-cambio{font-size:11.5px;font-weight:700;margin-top:3px;}
.ig-pill{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:700;
 border-radius:99px;padding:3px 11px;}
.ig-fila{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:14px;}
.ig-col{display:flex;flex-direction:column;gap:14px;}
.ig-caja{background:#fff;border:1px solid #DDE6DE;border-radius:16px;padding:14px 18px 16px;}
.ig-caja h2,.ig-h2{font-family:'Baloo 2',sans-serif;font-size:21px;font-weight:700;margin:0;line-height:1.2;color:#1B2A33;}
.ig-bajada{font-size:13px;color:#4A5B63;margin-top:1px;}
.ig-nota{font-size:11px;color:#4A5B63;margin-top:8px;}
.ig-marca-v{position:absolute;top:-29px;transform:translateX(-50%);background:#1B2A33;color:#fff;
 font-size:12.5px;font-weight:800;border-radius:7px;padding:2px 10px;white-space:nowrap;}
.ig-pico{position:absolute;top:-10px;left:50%;width:9px;height:9px;background:#1B2A33;
 transform:translateX(-50%) rotate(45deg);}
.ig-oxi{background:#FFF8E8;border:1px solid #F1DDAE;border-radius:16px;padding:12px 16px;
 display:flex;gap:12px;align-items:center;}
.ig-vida{display:flex;flex-direction:column;justify-content:space-between;gap:12px;}
.ig-grupos{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;}
.ig-grupo{text-align:center;}
.ig-gimg{height:80px;display:flex;align-items:center;justify-content:center;}
.ig-gbadge{display:inline-block;font-size:11.5px;font-weight:800;border-radius:99px;padding:2px 9px;margin-top:4px;}
.ig-gdesc{font-size:12px;color:#4A5B63;line-height:1.3;margin-top:3px;}
.ig-gnum{font-size:13px;color:#3A4D55;margin-top:2px;}
.ig-sub2{font-family:'Baloo 2',sans-serif;font-size:16px;font-weight:700;margin:0;}
.ig-tiles{display:flex;gap:7px;margin-top:34px;}
.ig-tile{flex:1;position:relative;border-radius:11px;padding:7px 4px;text-align:center;
 display:flex;flex-direction:column;}
.ig-tile b{font-size:13.5px;} .ig-tile span{font-size:11px;}
.ig-flora{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:8px;}
.ig-fl{text-align:center;} .ig-fn{font-family:'Baloo 2',sans-serif;font-size:15px;font-weight:700;margin-top:2px;}
.ig-fd{font-size:11.5px;color:#4A5B63;line-height:1.35;}
.ig-fa{display:flex;gap:10px;align-items:center;margin-top:8px;}
.ig-faimg{flex:0 0 86px;text-align:center;}
.ig-pie{background:#E3EFE6;border-radius:16px;padding:12px 18px;display:flex;align-items:center;gap:14px;}
.ig-creditos{display:flex;gap:14px;align-items:center;margin-top:12px;font-size:11px;line-height:1.5;color:#4A5B63;}
"""


# ---------- AYUDAS ----------
@lru_cache(maxsize=64)
def _b64(nombre):
    ruta = os.path.join(CARPETA_IMG, nombre)
    if not os.path.exists(ruta):
        return None
    with open(ruta, "rb") as f:
        return base64.b64encode(f.read()).decode()


def _img(nombre, alto):
    """<img> embebida en base64 (st.markdown no puede leer archivos locales)."""
    datos = _b64(nombre)
    if datos is None:
        return (f'<div style="height:{alto}px;min-width:{alto}px;border-radius:10px;'
                'background:#EAF2EA;display:flex;align-items:center;justify-content:center;'
                'color:#2B4A38;font-size:11px;">Imagen pendiente</div>')
    return (f'<img src="data:image/png;base64,{datos}" alt="" '
            f'style="height:{alto}px;max-width:100%;object-fit:contain;">')


def _mes(fila, a):
    """Mes equivalente del muestreo, ej. "septiembre 2026"."""
    return a.nombre_mes(fila["Mes"])


def _mes_corto(fila, a):
    return a.MESES[fila["Mes"].month - 1][:3].upper()


def _num(v, dec=1):
    """Número con coma decimal y punto de miles: 17466.7 -> "17.467"."""
    if pd.isna(v):
        return "—"
    return f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _ultimo_y_anterior(d, sitio, columna=None):
    """Último muestreo del sitio (por mes equivalente) y el anterior, si existe."""
    d = d[d["Sitio"] == sitio]
    if columna:
        d = d.dropna(subset=[columna])
    d = d.sort_values(["Mes", "Fecha"])
    if d.empty:
        return None, None
    ult = d.iloc[-1]
    ant = d[d["Mes"] < ult["Mes"]]
    return ult, (ant.iloc[-1] if not ant.empty else None)


def _cambio(actual, previo, fila_previa, a, dec=1, mejor="neutro"):
    """Línea "▲ 11,0 en agosto". mejor: "sube", "baja" o "neutro" (solo cambia el color)."""
    if fila_previa is None or pd.isna(previo):
        return f'<div class="ig-cambio" style="color:{GRIS};">· sin mes anterior</div>'
    mes = a.MESES[fila_previa["Mes"].month - 1]
    if round(actual, dec) == round(previo, dec):
        return f'<div class="ig-cambio" style="color:{GRIS};">= igual en {mes}</div>'
    sube = actual > previo
    color = GRIS
    if mejor != "neutro":
        bueno = sube if mejor == "sube" else not sube
        color = "#2F7D52" if bueno else "#B7791F"
    simbolo = "▲" if sube else "▼"
    return f'<div class="ig-cambio" style="color:{color};">{simbolo} {_num(previo, dec)} en {mes}</div>'


def _pill(texto, bg, fg, punto=None):
    p = (f'<span style="width:9px;height:9px;border-radius:50%;background:{punto};"></span>'
         if punto else "")
    return f'<span class="ig-pill" style="background:{bg};color:{fg};">{p}{texto}</span>'


def _card(titulo, valor, unidad, rango, color, estado, mes, cambio="", color_valor=TINTA):
    return (
        f'<div class="ig-card" style="border-top:6px solid {color};">'
        f'<div class="ig-card-top"><span class="ig-card-t">{titulo}</span>'
        f'<span class="ig-mes">{mes}</span></div>'
        f'<div class="ig-valor" style="color:{color_valor};">{valor}'
        f'<span class="ig-unidad">{unidad}</span></div>'
        f'<div class="ig-rango">{rango}</div>{cambio}'
        f'<div style="margin-top:auto;padding-top:8px;">{estado}</div></div>')


# ---------- DATOS ----------
def _datos(sitio, a):
    fq, fq_ant = _ultimo_y_anterior(a.df, sitio, "PH")
    co, co_ant = _ultimo_y_anterior(a.dfc, sitio, "E.coli")
    mi, mi_ant = _ultimo_y_anterior(a.dfm_i, sitio, "Indice")
    tx = pd.DataFrame(columns=["Taxon", "Grupo", "Cantidad"])
    if mi is not None:
        tx = a.dfm_t[(a.dfm_t["Sitio"] == sitio) & (a.dfm_t["Fecha"] == mi["Fecha"])]
    # promedio de temperatura del agua en el mismo mes de años anteriores
    prom_temp = None
    if fq is not None:
        hist = a.df[(a.df["Sitio"] == sitio) & a.df["Temp(agua)"].notna()]
        hist = hist[(hist["Mes"].dt.month == fq["Mes"].month) & (hist["Mes"].dt.year < fq["Mes"].year)]
        if not hist.empty:
            prom_temp = hist["Temp(agua)"].mean()
    return dict(fq=fq, fq_ant=fq_ant, co=co, co_ant=co_ant, mi=mi, mi_ant=mi_ant,
                tx=tx, prom_temp=prom_temp)


# ---------- SECCIONES ----------
def _encabezado(sitio, info, d, a):
    meses = [d[k]["Mes"] for k in ("fq", "co", "mi") if d[k] is not None]
    fecha = a.nombre_mes(max(meses)).capitalize()
    sub = info.get("subtitulo")
    sub = f"{sub} · Resumen del último monitoreo" if sub else "Resumen del último monitoreo"
    return (
        '<div class="ig-banda"><div class="ig-marca">'
        f'{_img("logo_snha.png", 74)}<div class="ig-divisor"></div>'
        f'<div><div class="ig-h1">{info.get("nombre", sitio)}</div>'
        f'<div class="ig-sub">{sub}</div></div></div>'
        f'<div class="ig-periodo"><div class="l">Último monitoreo</div>'
        f'<div class="v">{fecha}</div></div></div>')


def _snha():
    return (f'<div class="ig-suave ig-snha"><div class="t">{SNHA_TITULO}</div>'
            f'<div class="ig-texto" style="font-size:12.5px;line-height:1.45;">{SNHA_TEXTO}</div></div>')


def _resumen(d, a):
    """Frase "En resumen", agrupada por mes y escrita a partir de los estados."""
    partes = {}  # mes -> lista de frases

    def agregar(fila, frase):
        partes.setdefault(fila["Mes"], []).append(frase)

    if d["co"] is not None:
        agregar(d["co"], "las bacterias <i>E. coli</i> estuvieron en nivel "
                         f'<b>{a.clasificar(d["co"]["E.coli"]).lower()}</b>')
    if d["fq"] is not None and pd.notna(d["fq"].get("Promedio Oxigeno")):
        est = a.estado_rango(d["fq"]["Promedio Oxigeno"], *RANGO_OXIGENO)
        txt = {"ok": "dentro del rango", "bajo": "bajo el rango", "alto": "sobre el rango"}[est]
        agregar(d["fq"], f"el oxígeno estuvo <b>{txt}</b>")
    if d["mi"] is not None:
        agregar(d["mi"], "el índice de macroinvertebrados fue "
                         f'<b>{a.clase_indice(d["mi"]["Indice"]).lower()}</b>')
    if not partes:
        return ""
    meses = sorted(partes, reverse=True)
    con_anio = len({m.year for m in meses}) > 1
    oraciones = []
    for i, m in enumerate(meses):
        nombre = a.nombre_mes(m) if con_anio else a.MESES[m.month - 1]
        lista = partes[m]
        frase = lista[0] if len(lista) == 1 else ", ".join(lista[:-1]) + " y " + lista[-1]
        oraciones.append(f'{"en" if i == 0 else "En"} {nombre} {frase}.')
    return f'<div class="ig-resumen"><b>En resumen:</b> {" ".join(oraciones)}</div>'


def _card_vacia(titulo, texto):
    """Tarjeta gris para un parámetro sin datos (o que no se mide en el sitio)."""
    return (
        '<div class="ig-card" style="border-top:6px solid #C9D4CC;background:#FAFBFA;">'
        f'<div class="ig-card-top"><span class="ig-card-t">{titulo}</span></div>'
        '<div class="ig-valor" style="color:#B6C2BA;">—</div>'
        f'<div class="ig-rango">{texto}</div></div>')


def _tarjetas(d, a, info):
    t = []
    solo_ecoli = info.get("solo_ecoli")  # solo Catrico Pedro Montt
    fq, fa = d["fq"], d["fq_ant"]
    if fq is None:
        if solo_ecoli:
            t += [_card_vacia(x, "No se mide en este sitio")
                  for x in ("Temp. del agua", "pH", "Oxígeno disuelto")]
    else:
        mes = _mes_corto(fq, a)
        temp = fq.get("Temp(agua)")
        if pd.notna(temp):
            if d["prom_temp"] is not None:
                rango = f'Promedio {a.MESES[fq["Mes"].month - 1][:3]}.: {_num(d["prom_temp"])} °C'
            else:
                rango = "Sin años anteriores para comparar"
            t.append(_card("Temp. del agua", _num(temp), "°C", rango, a.ESTADOS["info"][0], "",
                           mes, _cambio(temp, fa.get("Temp(agua)") if fa is not None else None, fa, a)))
        for titulo, col, unidad, rango_txt, (lo, hi), mejor in [
                ("pH", "PH", "", "Óptimo 6,5 a 8,5", RANGO_PH, "neutro"),
                ("Oxígeno disuelto", "Promedio Oxigeno", "ppm", "Óptimo 4 a 11 ppm", RANGO_OXIGENO, "sube")]:
            v = fq.get(col)
            if pd.isna(v):
                continue
            color, etiqueta, bg, fg = a.ESTADOS[a.estado_rango(v, lo, hi)]
            t.append(_card(titulo, _num(v), unidad, rango_txt, color, _pill(etiqueta, bg, fg), mes,
                           _cambio(v, fa.get(col) if fa is not None else None, fa, a, mejor=mejor)))
    co, ca = d["co"], d["co_ant"]
    if co is not None:
        v = co["E.coli"]
        clase = a.clasificar(v)
        bg, fg, punto = a.ESTILOS_BADGE[clase]
        t.append(_card("<i>E. coli</i>", _num(v, 0), "/100 mL", "Peligroso sobre 1.000", punto,
                       _pill(clase, bg, fg, punto), _mes_corto(co, a),
                       _cambio(v, ca["E.coli"] if ca is not None else None, ca, a, 0, "baja")))
    mi, ma = d["mi"], d["mi_ant"]
    if mi is None:
        if solo_ecoli:
            t.append(_card_vacia("Macroinvertebrados", "No se mide en este sitio"))
    else:
        v = mi["Indice"]
        clase = a.clase_indice(v)
        rango = dict((c[0], c[1]) for c in a.CLASES)[clase]
        t.append(_card("Macroinvertebrados", _num(v, 0), "índice", f"{clase}: {rango}",
                       a.COLOR_CLASE_BARRA[clase],
                       _pill(clase, a.COLOR_CLASE_BARRA[clase], a.TXT_CLASE[clase]), _mes_corto(mi, a),
                       _cambio(v, ma["Indice"] if ma is not None else None, ma, a, 0, "sube"),
                       a.COLOR_CLASE_TXT[clase]))
    return f'<div class="ig-cards">{"".join(t)}</div>' if t else ""


def _medidor(v, a):
    p = a.posicion(v)
    etiquetas = "".join(
        f'<div><b style="font-size:13px;color:{a.COLOR_ECOLI_TXT[n]};">{n}</b>'
        f'<div style="font-size:11px;color:{GRIS};">{r}</div></div>'
        for n, r, _, _ in a.NIVELES_ECOLI)
    return (
        '<div style="position:relative;margin:34px 4px 0;">'
        '<div style="height:14px;border-radius:99px;background:linear-gradient(to right,'
        '#4FA774 0 33.3%,#E3A82B 33.3% 66.6%,#CF4B3B 66.6% 100%);"></div>'
        f'<div style="position:absolute;top:-5px;left:{p}%;width:5px;height:24px;margin-left:-2.5px;'
        'background:#1B2A33;border-radius:3px;"></div>'
        f'<div class="ig-marca-v" style="left:{p}%;">{_num(v, 0)}</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr 1fr;margin-top:6px;text-align:center;">'
        f'{etiquetas}</div></div>')


def _caja_ecoli(d, a):
    co = d["co"]
    if co is None:
        return ""
    return (
        '<div class="ig-caja"><h2 class="ig-h2">¿Qué significa <i>E. coli</i>?</h2>'
        '<div style="display:flex;gap:12px;align-items:flex-start;margin-top:6px;">'
        f'<div style="flex:0 0 58px;">{_img(GOTA_ECOLI.get(a.clasificar(co["E.coli"]), "gota_ecoli.png"), 58)}</div>'
        f'<div class="ig-texto" style="font-size:14px;">{TEXTO_ECOLI}</div></div>'
        f'{_medidor(co["E.coli"], a)}'
        f'<div class="ig-nota">Colonias en 100 mL · muestreo de {_mes(co, a)}</div></div>')


def _caja_oxigeno(d, info, a):
    fq = d["fq"]
    if fq is None or pd.isna(fq.get("Promedio Oxigeno")):
        return ""
    v = fq["Promedio Oxigeno"]
    est = a.estado_rango(v, *RANGO_OXIGENO)
    titulo = {"ok": "Oxígeno en rango.", "bajo": "Poco oxígeno.", "alto": "Mucho oxígeno."}[est]
    pez = info.get("pez_oxigeno", PEZ_OXIGENO)
    quien = f"Peces como {pez[0]}" if pez else "Los peces"
    imagen = f'<div style="flex:0 0 110px;">{_img(pez[1], 40)}</div>' if pez else ""
    return (
        f'<div class="ig-oxi">{imagen}<div class="ig-texto" style="font-size:13px;">'
        f'<b>{titulo}</b> {quien} necesitan entre 4 y 11 ppm. '
        f'En {_mes(fq, a)} había <b>{_num(v)} ppm</b>.</div></div>')


def _caja_contexto(info):
    if not info.get("contexto"):
        return ""
    return (f'<div class="ig-suave ig-texto" style="flex:1;font-size:12.5px;">'
            f'<b>¿Cómo leer estos resultados?</b> {info["contexto"]}</div>')


def _tiles_clase(v, clase, a):
    out = ""
    for nombre, rango, bg in a.CLASES:
        sel = nombre == clase
        marca = (f'<div class="ig-marca-v" style="left:50%;">{_num(v, 0)}</div>'
                 '<div class="ig-pico"></div>') if sel else ""
        out += (f'<div class="ig-tile" style="background:{bg};color:{a.TXT_CLASE[nombre]};'
                f'opacity:{1 if sel else .48};border:3px solid {TINTA if sel else "transparent"};">'
                f'{marca}<b>{nombre}</b><span>{rango}</span></div>')
    return f'<div class="ig-tiles">{out}</div>'


def _caja_macro(d, a):
    mi = d["mi"]
    if mi is None:
        return ""
    clase = a.clase_indice(mi["Indice"])
    cuenta = d["tx"]["Grupo"].value_counts()
    n = {g: int(cuenta.get(g, 0)) for g in (1, 2, 3)}
    grupos = ""
    for g in (1, 2, 3):
        nombre, bg, fg = a.GRUPOS[g]
        grupos += (
            f'<div class="ig-grupo"><div class="ig-gimg">{_img(f"grupo_{g}.png", 72)}</div>'
            f'<span class="ig-gbadge" style="background:{bg};color:{fg};">Grupo {g}</span>'
            f'<div class="ig-fn" style="font-size:15px;line-height:1.1;margin-top:3px;">{nombre.capitalize()}</div>'
            f'<div class="ig-gdesc">{DESC_GRUPO[g]}</div>'
            f'<div class="ig-gnum"><b>{n[g]}</b> tipo{"" if n[g] == 1 else "s"}</div></div>')
    return (
        '<div class="ig-caja ig-vida">'
        '<div><h2 class="ig-h2">Vida en el agua</h2>'
        '<div class="ig-bajada">Los macroinvertebrados nos cuentan cómo está el agua</div></div>'
        f'<div class="ig-grupos">{grupos}</div>'
        f'<div><div class="ig-sub2">Índice de este sitio: {_num(mi["Indice"], 0)} · {clase} '
        f'<span style="font-family:Nunito,sans-serif;font-size:12px;font-weight:600;color:{GRIS};">'
        f'{_mes(mi, a)}</span></div>{_tiles_clase(mi["Indice"], clase, a)}</div>'
        f'<div class="ig-texto" style="font-size:13px;">{a.frase_macro({g for g in n if n[g]})}</div>'
        '</div>')


def _caja_flora(info):
    flora = info.get("flora", FLORA_LOCAL)
    if not flora:
        return ""
    items = "".join(
        f'<div class="ig-fl">{_img(img, 70)}<div class="ig-fn">{nombre}</div>'
        f'<div class="ig-fd">{texto}</div></div>'
        for nombre, img, texto in flora)
    return f'<div class="ig-caja"><h2 class="ig-h2">Flora local</h2><div class="ig-flora">{items}</div></div>'


def _caja_fauna(info):
    fauna = info.get("fauna", VECINOS)
    if not fauna:
        return ""
    items = "".join(
        f'<div class="ig-fa"><div class="ig-faimg">{_img(img, 44)}</div>'
        f'<div class="ig-fd">{texto}</div></div>'
        for img, texto in fauna)
    return f'<div class="ig-caja"><h2 class="ig-h2">Vecinos del humedal</h2>{items}</div>'


def _fila(izquierda, derecha):
    """Dos columnas de igual alto; si falta una, la otra ocupa todo el ancho."""
    cols = [c for c in (izquierda, derecha) if c]
    if not cols:
        return ""
    plantilla = "1fr 1fr" if len(cols) == 2 else "1fr"
    return f'<div class="ig-fila" style="grid-template-columns:{plantilla};">{"".join(cols)}</div>'


def _qr():
    if not URL_DASHBOARD:
        return ""
    try:
        import segno
    except ImportError:
        return ""
    svg = segno.make(URL_DASHBOARD, error="m").svg_inline(scale=3, border=0, dark=TINTA)
    return f'<div style="flex:0 0 auto;">{svg.replace(chr(10), "")}</div>'


def _pie():
    return (
        f'<div class="ig-pie">{_img("corazon.png", 38)}'
        '<div style="flex:1;"><div class="titulo" style="font-size:19px;font-weight:700;">'
        '¡Cuidemos nuestro humedal!</div>'
        '<div style="font-size:13px;color:#3A4D55;">No dejes basura, mantén a las mascotas fuera '
        'del agua y respeta la vida silvestre.</div></div>'
        f'{_img("basura.png", 38)}</div>'
        '<div class="ig-creditos"><div style="flex:1;">'
        f'<b>Fuente:</b> {FUENTE}<br>Generado el {date.today():%d-%m-%Y}'
        f'{" · Ve el historial completo en el dashboard." if URL_DASHBOARD else ""}</div>'
        f'{_qr()}</div>')


# ---------- API ----------
def html_infografia(sitio, a):
    """La infografía completa del sitio como un bloque HTML (o None si no hay datos)."""
    d = _datos(sitio, a)
    if d["fq"] is None and d["co"] is None and d["mi"] is None:
        return None
    info = SITIOS_INFO.get(sitio, {})
    macro = _caja_macro(d, a)
    contexto = _caja_contexto(info)
    izquierda = [x for x in (_caja_ecoli(d, a), _caja_oxigeno(d, info, a)) if x]
    # sin macroinvertebrados (ej. Catrico Pedro Montt) todo va en una columna de ancho completo
    derecha = macro
    izquierda.append(contexto)
    izquierda = "".join(x for x in izquierda if x)
    izquierda = f'<div class="ig-col">{izquierda}</div>' if izquierda else ""
    css = " ".join(CSS.split())
    return (
        f'<style>{css}</style><div class="ig">'
        + _encabezado(sitio, info, d, a)
        + _snha()
        + _resumen(d, a)
        + _tarjetas(d, a, info)
        + _fila(izquierda, derecha)
        + _fila(_caja_flora(info), _caja_fauna(info))
        + _pie()
        + '</div>')


def nombre_archivo(sitio, a, extension="html"):
    """Ej.: infografia_catrico_2026-10.html (año-mes del último monitoreo)."""
    d = _datos(sitio, a)
    meses = [d[k]["Mes"] for k in ("fq", "co", "mi") if d[k] is not None]
    sufijo = f"_{max(meses):%Y-%m}" if meses else ""
    return f"infografia_{a.slug(sitio)}{sufijo}.{extension}"


def html_descarga(sitio, a):
    """Página HTML independiente. Se abre en cualquier navegador y trae dos botones:
    guardar como imagen PNG e imprimir / guardar como PDF (ajustada a una hoja A4)."""
    cuerpo = html_infografia(sitio, a)
    if cuerpo is None:
        return None
    titulo = SITIOS_INFO.get(sitio, {}).get("nombre", sitio)
    png = nombre_archivo(sitio, a, "png")
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Infografía – {titulo}</title>
<link href="https://fonts.googleapis.com/css2?family=Baloo+2:wght@600;700;800&family=Nunito:ital,wght@0,400;0,600;0,700;0,800;1,400&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"></script>
<style>
  * {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  body {{ margin: 0; background: #EEF3EE; font-family: 'Nunito', sans-serif; }}
  .barra {{ width: 900px; max-width: 100%; margin: 20px auto 0; display: flex; gap: 10px; flex-wrap: wrap; }}
  .barra button {{ font: 700 15px 'Nunito', sans-serif; border: 0; border-radius: 99px;
                   padding: 10px 18px; background: #2F6B4F; color: #fff; cursor: pointer; }}
  .barra button.sec {{ background: #fff; color: #2F6B4F; border: 2px solid #2F6B4F; }}
  .hoja {{ width: 900px; margin: 14px auto 30px; background: #fff; padding: 24px 26px;
           border-radius: 18px; }}
  @page {{ size: A4; margin: 8mm; }}
  @media print {{
    body {{ background: #fff; }}
    .barra {{ display: none; }}
    .hoja {{ margin: 0 auto; border-radius: 0; padding: 10px 14px; }}
  }}
</style>
</head>
<body>
<div class="barra">
  <button onclick="guardarPNG()">Guardar como imagen (PNG)</button>
  <button class="sec" onclick="window.print()">Imprimir o guardar como PDF</button>
</div>
<div class="hoja" id="hoja">{cuerpo}</div>
<script>
// Al imprimir, la infografía se ajusta para llenar una hoja A4 completa:
// si es muy alta, se ensancha; si es muy baja, se estira hacia abajo repartiendo el espacio
// entre las secciones. Después se escala para que ocupe todo el ancho de la hoja.
const ANCHO_A4 = 700, ALTO_A4 = 990;  // área útil de una hoja A4, con margen de seguridad
const PROPORCION = ANCHO_A4 / ALTO_A4;
function ajustar() {{
  const h = document.getElementById("hoja");
  const ig = h.querySelector(".ig");
  restaurar();
  let ancho = 900;
  while (ancho < 1300 && ancho / h.offsetHeight < PROPORCION) {{
    ancho += 10;
    h.style.width = ancho + "px";
  }}
  const altoObjetivo = ancho / PROPORCION;
  if (h.offsetHeight < altoObjetivo) {{
    const relleno = h.offsetHeight - ig.offsetHeight;
    ig.style.minHeight = (altoObjetivo - relleno) + "px";
    ig.classList.add("ig-estirada");
  }}
  h.style.zoom = ANCHO_A4 / ancho;
}}
function restaurar() {{
  const h = document.getElementById("hoja");
  const ig = h.querySelector(".ig");
  h.style.zoom = 1;
  h.style.width = "900px";
  ig.style.minHeight = "";
  ig.classList.remove("ig-estirada");
}}
window.addEventListener("beforeprint", ajustar);
window.addEventListener("afterprint", restaurar);

async function guardarPNG() {{
  if (typeof html2canvas === "undefined") {{
    alert("Para guardar la imagen se necesita conexión a internet. También puedes usar Imprimir → Guardar como PDF.");
    return;
  }}
  await document.fonts.ready;
  const lienzo = await html2canvas(document.getElementById("hoja"), {{ scale: 2, backgroundColor: "#ffffff" }});
  const enlace = document.createElement("a");
  enlace.download = "{png}";
  enlace.href = lienzo.toDataURL("image/png");
  enlace.click();
}}
</script>
</body>
</html>"""


@st.dialog("Infografía del humedal", width="large")
def abrir(sitio, a):
    h = html_infografia(sitio, a)
    if h is None:
        st.info("Aún no hay muestreos para este sitio.")
        return
    st.download_button(
        "Descargar infografía",
        data=html_descarga(sitio, a),
        file_name=nombre_archivo(sitio, a),
        mime="text/html",
        icon=":material/download:",
        on_click="ignore",  # no cierra la ventana al descargar
    )
    st.caption("Se descarga como página web: ábrela y usa sus botones para guardarla "
               "como imagen (PNG) o imprimirla / guardarla como PDF en una hoja.")
    st.markdown(h, unsafe_allow_html=True)