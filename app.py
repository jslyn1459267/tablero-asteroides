"""
Tablero: asteroides que pasan cerca de la Tierra
Fuente: NASA NeoWs (Near Earth Object Web Service) - https://api.nasa.gov

El token NUNCA va en este archivo. Se lee de st.secrets:
  - En tu equipo:        .streamlit/secrets.toml   (no se sube a GitHub)
  - En Streamlit Cloud:  Settings > Secrets
"""

import datetime as dt
import textwrap

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
URL_FEED = "https://api.nasa.gov/neo/rest/v1/feed"
MAX_DIAS = 84  # 12 semanas como máximo, para no agotar el límite de la API

# Paleta del curso
GRIS = "#B9C3D1"   # contexto
AZUL = "#1C4C9A"   # lo que se destaca

# Categorías de tamaño (diámetro estimado). 140 m es el umbral que usa la NASA
# para considerar a un objeto capaz de causar daño regional.
CORTES = [0, 25, 50, 140, 1000, np.inf]
CATEGORIAS = ["Menos de 25 m", "25 a 50 m", "50 a 140 m", "140 m a 1 km", "Más de 1 km"]

MESES = ["ene", "feb", "mar", "abr", "may", "jun",
         "jul", "ago", "sep", "oct", "nov", "dic"]


def fecha_es(f) -> str:
    """Fecha corta en español: 3 nov 2026."""
    return f"{f.day} {MESES[f.month - 1]} {f.year}"


def en_minuscula(texto: str) -> str:
    return texto[0].lower() + texto[1:]


# ---------------------------------------------------------------------------
# Datos: consulta a la API (con caché) y limpieza
# ---------------------------------------------------------------------------
class ErrorAPI(Exception):
    """Error de la API con un mensaje listo para mostrarse al usuario."""


@st.cache_data(ttl=60 * 60 * 6, show_spinner=False)
def consultar_semana(token: str, inicio: str, fin: str) -> dict:
    """Pide a la API una semana de acercamientos (la API acepta máximo 7 días).

    Está dentro de @st.cache_data: mover un control NO vuelve a llamar a la API
    si esa semana ya se descargó. Si algo falla se lanza ErrorAPI, y Streamlit
    no guarda en caché los errores, así que el siguiente intento sí consulta.
    """
    parametros = {"start_date": inicio, "end_date": fin, "api_key": token}
    try:
        r = requests.get(URL_FEED, params=parametros, timeout=20)
    except requests.exceptions.Timeout:
        raise ErrorAPI("La API de la NASA tardó demasiado en responder. "
                       "Intenta de nuevo en unos minutos.") from None
    except requests.exceptions.RequestException:
        raise ErrorAPI("No fue posible conectarse con la API de la NASA. "
                       "Revisa tu conexión a internet.") from None

    if r.status_code == 403:
        raise ErrorAPI("La API rechazó el token (código 403). Revisa que la llave "
                       "guardada en Secrets sea correcta y esté vigente.")
    if r.status_code == 429:
        raise ErrorAPI("Se agotó el límite de consultas de la API (código 429). "
                       "Espera una hora o elige un periodo más corto.")
    if r.status_code != 200:
        raise ErrorAPI(f"La API respondió con un error (código {r.status_code}). "
                       "Intenta más tarde.")

    try:
        datos = r.json()
    except ValueError:
        raise ErrorAPI("La API devolvió una respuesta que no es JSON.") from None

    if not isinstance(datos, dict) or "near_earth_objects" not in datos:
        raise ErrorAPI("La respuesta de la API no tiene el formato esperado.")
    return datos["near_earth_objects"]


def semanas(inicio: dt.date, fin: dt.date):
    """Divide el periodo en semanas de lunes a domingo.

    Usar siempre la misma cuadrícula semanal hace que, al mover el rango de
    fechas, las semanas ya descargadas se tomen de la caché.
    """
    lunes = inicio - dt.timedelta(days=inicio.weekday())
    while lunes <= fin:
        yield lunes, lunes + dt.timedelta(days=6)
        lunes += dt.timedelta(days=7)


def limpiar(bloques: list) -> pd.DataFrame:
    """Convierte el JSON anidado de la API en una tabla limpia."""
    filas = []
    for bloque in bloques:
        for lista in bloque.values():
            for neo in lista:
                try:
                    acerc = neo["close_approach_data"][0]
                    diam = neo["estimated_diameter"]["meters"]
                    nombre = str(neo["name"]).strip()
                    if nombre.startswith("(") and nombre.endswith(")"):
                        nombre = nombre[1:-1]
                    filas.append({
                        "id": str(neo["id"]),
                        "nombre": nombre,
                        "fecha": acerc["close_approach_date"],
                        "diametro_m": (float(diam["estimated_diameter_min"])
                                       + float(diam["estimated_diameter_max"])) / 2,
                        "velocidad_kms": float(acerc["relative_velocity"]["kilometers_per_second"]),
                        "distancia_dl": float(acerc["miss_distance"]["lunar"]),
                        "magnitud_h": float(neo["absolute_magnitude_h"]),
                        "peligroso": bool(neo["is_potentially_hazardous_asteroid"]),
                    })
                except (KeyError, IndexError, TypeError, ValueError):
                    continue  # registro incompleto: se descarta

    columnas = ["id", "nombre", "fecha", "diametro_m", "velocidad_kms",
                "distancia_dl", "magnitud_h", "peligroso"]
    df = pd.DataFrame(filas, columns=columnas)
    if df.empty:
        return df

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df.dropna()
    df = df.drop_duplicates(subset=["id", "fecha"])
    df = df[(df["diametro_m"] > 0) & (df["velocidad_kms"] > 0) & (df["distancia_dl"] >= 0)]
    df["tamano"] = pd.cut(df["diametro_m"], bins=CORTES, labels=CATEGORIAS, right=False)
    return df.sort_values("fecha").reset_index(drop=True)


def cargar(token: str, inicio: dt.date, fin: dt.date) -> pd.DataFrame:
    bloques = [consultar_semana(token, a.isoformat(), b.isoformat())
               for a, b in semanas(inicio, fin)]
    df = limpiar(bloques)
    if df.empty:
        return df
    en_rango = (df["fecha"] >= pd.Timestamp(inicio)) & (df["fecha"] <= pd.Timestamp(fin))
    return df[en_rango].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Gráficas. Cada título se calcula con los datos filtrados: dice el hallazgo.
# ---------------------------------------------------------------------------
def envolver(texto: str, ancho: int = 58) -> str:
    return "<br>".join(textwrap.wrap(texto, ancho))


def estilo(fig, titulo, eje_x, eje_y, leyenda=False):
    fig.update_layout(
        title=dict(text=envolver(titulo), x=0, xanchor="left",
                   font=dict(size=16, color="#1F2937")),
        template="simple_white",
        height=420,
        margin=dict(l=10, r=20, t=80, b=10),
        showlegend=leyenda,
        legend=dict(orientation="h", yanchor="top", y=-0.22, x=0, title_text=""),
        font=dict(size=13),
    )
    fig.update_xaxes(title_text=eje_x)
    fig.update_yaxes(title_text=eje_y)
    return fig


def fig_distribucion(df: pd.DataFrame):
    """Distribución: ¿cómo se reparten los tamaños? ¿Hay casos extremos?"""
    log_d = np.log10(df["diametro_m"])
    inicio = np.floor(log_d.min() * 10) / 10
    fin = np.ceil(log_d.max() * 10) / 10 + 0.1
    cajas = dict(start=inicio, end=fin, size=0.1)
    grande = df["diametro_m"] >= 140

    fig = go.Figure()
    fig.add_histogram(x=log_d[~grande], xbins=cajas, marker_color=GRIS,
                      name="Menos de 140 m", hovertemplate="%{y} asteroides<extra></extra>")
    fig.add_histogram(x=log_d[grande], xbins=cajas, marker_color=AZUL,
                      name="140 m o más (pueden causar daño regional)",
                      hovertemplate="%{y} asteroides<extra></extra>")
    fig.update_layout(barmode="stack", bargap=0.05)

    marcas = [t for t in [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
              if inicio - 0.1 <= np.log10(t) <= fin + 0.1]
    fig.update_xaxes(tickvals=np.log10(marcas), ticktext=[f"{t:,}" for t in marcas])

    mediana = df["diametro_m"].median()
    n_grandes = int(grande.sum())
    if n_grandes == 0:
        titulo = f"La mitad mide menos de {mediana:.0f} m y ninguno llega a 140 m"
    elif n_grandes == len(df):
        titulo = f"Todos los asteroides de la vista miden 140 m o más (mediana: {mediana:.0f} m)"
    else:
        verbo = "supera" if n_grandes == 1 else "superan"
        solo = "solo " if n_grandes / len(df) < 0.25 else ""
        titulo = (f"La mitad mide menos de {mediana:.0f} m; {solo}{n_grandes} "
                  f"de {len(df)} {verbo} los 140 m")
    ambos = 0 < n_grandes < len(df)
    return estilo(fig, titulo, "Diámetro estimado (m, escala logarítmica)",
                  "Número de asteroides", leyenda=ambos)


def fig_comparacion(df: pd.DataFrame):
    """Comparación: ¿qué grupo de tamaño pasa más cerca de la Tierra?"""
    resumen = (df.groupby("tamano", observed=True)["distancia_dl"]
                 .agg(["median", "size"]).reset_index())
    resumen["tamano"] = resumen["tamano"].astype(str)
    i_min = resumen["median"].idxmin()
    colores = [AZUL if i == i_min else GRIS for i in resumen.index]

    fig = go.Figure(go.Bar(
        x=resumen["median"], y=resumen["tamano"], orientation="h",
        marker_color=colores,
        text=[f"{m:.1f} DL · {n} ast." for m, n in zip(resumen["median"], resumen["size"])],
        textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: mediana de %{x:.1f} distancias lunares<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(range=[0, resumen["median"].max() * 1.35])

    cat = resumen.loc[i_min, "tamano"]
    val = resumen.loc[i_min, "median"]
    if len(resumen) == 1:
        titulo = f"Los de {en_minuscula(cat)} pasan, en mediana, a {val:.1f} distancias lunares"
    else:
        titulo = (f"Los de {en_minuscula(cat)} son los que pasan más cerca: "
                  f"mediana de {val:.1f} distancias lunares")
    return estilo(fig, titulo,
                  "Distancia de paso, mediana (distancias lunares; 1 DL = 384,400 km)",
                  "Diámetro estimado")


def fig_relacion(df: pd.DataFrame):
    """Relación: ¿los asteroides más grandes llegan más rápido?"""
    fig = go.Figure()
    for es_peligroso, color, nombre, opacidad in [
        (False, GRIS, "No peligroso", 0.7),
        (True, AZUL, "Potencialmente peligroso (NASA)", 0.95),
    ]:
        sub = df[df["peligroso"] == es_peligroso]
        if sub.empty:
            continue
        fig.add_scatter(
            x=sub["diametro_m"], y=sub["velocidad_kms"], mode="markers", name=nombre,
            marker=dict(color=color, size=8, opacity=opacidad, line=dict(width=0)),
            text=sub["nombre"],
            hovertemplate="%{text}<br>%{x:,.0f} m · %{y:.1f} km/s<extra></extra>",
        )
    fig.update_xaxes(type="log")

    rho = np.nan
    if len(df) >= 3 and df["diametro_m"].nunique() > 1 and df["velocidad_kms"].nunique() > 1:
        rho = df["diametro_m"].rank().corr(df["velocidad_kms"].rank())  # Spearman

    if np.isnan(rho):
        titulo = "Hay muy pocos datos para medir si el tamaño se relaciona con la velocidad"
    elif abs(rho) < 0.1:
        titulo = f"El tamaño no anticipa la velocidad: grandes y chicos llegan igual de rápido (ρ = {rho:.2f})"
    elif abs(rho) < 0.3:
        sentido = "rápido" if rho > 0 else "lento"
        titulo = f"Los más grandes llegan apenas un poco más {sentido} (relación débil, ρ = {rho:.2f})"
    else:
        sentido = "rápido" if rho > 0 else "lento"
        titulo = f"A mayor tamaño, el asteroide tiende a llegar más {sentido} (ρ = {rho:.2f})"

    ambos = df["peligroso"].nunique() > 1
    return estilo(fig, titulo, "Diámetro estimado (m, escala logarítmica)",
                  "Velocidad relativa a la Tierra (km/s)", leyenda=ambos)


def fig_evolucion(df: pd.DataFrame, inicio: dt.date, fin: dt.date):
    """Evolución: ¿cuántos acercamientos hubo cada día?"""
    dias = pd.date_range(inicio, fin, freq="D")
    por_dia = df.groupby("fecha").size().reindex(dias, fill_value=0)
    promedio = por_dia.mean()
    dia_pico = por_dia.idxmax()
    n_pico = int(por_dia.max())

    fig = go.Figure()
    fig.add_scatter(x=por_dia.index, y=por_dia.values, mode="lines+markers",
                    line=dict(color=GRIS, width=2), marker=dict(color=GRIS, size=5),
                    hovertemplate="%{x|%d/%m/%Y}: %{y} asteroides<extra></extra>",
                    name="Asteroides por día")
    fig.add_hline(y=promedio, line=dict(color=GRIS, dash="dash", width=1),
                  annotation_text=f"Promedio: {promedio:.1f}",
                  annotation_position="top left", annotation_font_color="#6B7280")
    fig.add_scatter(x=[dia_pico], y=[n_pico], mode="markers",
                    marker=dict(color=AZUL, size=12), name="Día con más acercamientos",
                    hovertemplate="Pico: %{y} asteroides<extra></extra>")
    fig.update_yaxes(rangemode="tozero")

    titulo = (f"El día con más acercamientos fue el {fecha_es(dia_pico)} ({n_pico}); "
              f"en promedio pasan {promedio:.1f} al día")
    return estilo(fig, titulo, "Fecha de máximo acercamiento",
                  "Asteroides por día (conteo)")


# ---------------------------------------------------------------------------
# Aplicación
# ---------------------------------------------------------------------------
def leer_token():
    try:
        token = st.secrets["nasa_token"]
    except Exception:  # no existe secrets.toml o no tiene la llave
        return None
    token = str(token).strip()
    if not token or token == "AQUI_VA_TU_TOKEN":
        return None
    return token


def main():
    st.set_page_config(page_title="Asteroides cerca de la Tierra", page_icon="☄️",
                       layout="wide")
    st.title("☄️ Asteroides que pasan cerca de la Tierra")
    st.caption("Datos de la NASA (NeoWs): cada registro es un asteroide en su día de "
               "máximo acercamiento. DL = distancia lunar (384,400 km).")

    # --- 1. Token -------------------------------------------------------------
    token = leer_token()
    if token is None:
        st.error("No encontré el token de la API de la NASA. Agrega la línea "
                 "`nasa_token = \"...\"` en `.streamlit/secrets.toml` (en tu equipo) "
                 "o en **Settings → Secrets** (en Streamlit Cloud).")
        st.stop()

    # --- 2. Periodo (controla qué se pide a la API) -----------------------------
    st.sidebar.header("Filtros")
    hoy = dt.date.today()
    periodo = st.sidebar.date_input(
        "Periodo de acercamiento",
        value=(hoy - dt.timedelta(days=27), hoy),
        min_value=dt.date(2000, 1, 1),
        max_value=hoy + dt.timedelta(days=60),
        help=f"Máximo {MAX_DIAS} días. Puede incluir fechas futuras: "
             "la NASA publica los acercamientos ya calculados.",
    )
    if not isinstance(periodo, (tuple, list)) or len(periodo) != 2:
        st.info("Elige la fecha final del periodo en la barra lateral.")
        st.stop()
    inicio, fin = periodo
    if (fin - inicio).days + 1 > MAX_DIAS:
        st.warning(f"El periodo elegido tiene {(fin - inicio).days + 1} días. "
                   f"Elige como máximo {MAX_DIAS} días para no agotar el límite de la API.")
        st.stop()

    # --- 3. Descarga -----------------------------------------------------------
    try:
        with st.spinner("Consultando la API de la NASA…"):
            datos = cargar(token, inicio, fin)
    except ErrorAPI as e:
        st.error(str(e))
        st.stop()
    except Exception:
        st.error("Ocurrió un error inesperado al procesar la respuesta de la API.")
        st.stop()

    if datos.empty:
        st.warning("La API no devolvió asteroides para ese periodo. Prueba con otras fechas.")
        st.stop()

    # --- 4. Resto de controles (actúan sobre los datos descargados) -----------
    tamanos = st.sidebar.multiselect(
        "Tamaño del asteroide",
        options=CATEGORIAS,
        default=CATEGORIAS,
    )
    tipo = st.sidebar.radio(
        "Clasificación de la NASA",
        ["Todos", "Solo potencialmente peligrosos", "Solo no peligrosos"],
    )
    tope = float(max(1.0, np.ceil(datos["distancia_dl"].max())))
    dist_max = st.sidebar.slider(
        "Distancia máxima de paso (DL)",
        min_value=0.0, max_value=tope, value=tope, step=0.5,
        help="Deja fuera a los que pasaron más lejos que este valor.",
    )

    vista = datos[datos["tamano"].astype(str).isin(tamanos)
                  & (datos["distancia_dl"] <= dist_max)]
    if tipo == "Solo potencialmente peligrosos":
        vista = vista[vista["peligroso"]]
    elif tipo == "Solo no peligrosos":
        vista = vista[~vista["peligroso"]]

    st.sidebar.caption(f"Descargados: {len(datos):,} asteroides · En la vista: {len(vista):,}")

    if vista.empty:
        st.warning("No hay asteroides que cumplan con los filtros elegidos. "
                   "Amplía el periodo, la distancia o los tamaños.")
        st.stop()

    # --- 5. Indicadores --------------------------------------------------------
    n = len(vista)
    n_pel = int(vista["peligroso"].sum())
    cercano = vista.loc[vista["distancia_dl"].idxmin()]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Asteroides en la vista", f"{n:,}",
              help=f"Del {fecha_es(inicio)} al {fecha_es(fin)}")
    c2.metric("Potencialmente peligrosos", f"{n_pel:,} ({n_pel / n:.0%})")
    c3.metric("Paso más cercano", f"{cercano['distancia_dl']:.2f} DL",
              help=f"{cercano['nombre']}, el {fecha_es(cercano['fecha'])} "
                   f"({cercano['distancia_dl'] * 384400:,.0f} km)")
    c4.metric("Velocidad mediana", f"{vista['velocidad_kms'].median():.1f} km/s")

    st.divider()

    # --- 6. Gráficas -----------------------------------------------------------
    config = {"displaylogo": False}
    g1, g2 = st.columns(2)
    g1.plotly_chart(fig_distribucion(vista), config=config)
    g2.plotly_chart(fig_comparacion(vista), config=config)
    g3, g4 = st.columns(2)
    g3.plotly_chart(fig_relacion(vista), config=config)
    g4.plotly_chart(fig_evolucion(vista, inicio, fin), config=config)

    with st.expander("Ver los datos de la vista"):
        tabla = vista.rename(columns={
            "nombre": "Nombre", "fecha": "Fecha", "diametro_m": "Diámetro (m)",
            "velocidad_kms": "Velocidad (km/s)", "distancia_dl": "Distancia (DL)",
            "magnitud_h": "Magnitud absoluta (H)", "peligroso": "Potencialmente peligroso",
            "tamano": "Tamaño",
        }).drop(columns=["id"])
        st.dataframe(tabla, hide_index=True)

    st.caption("Fuente: NASA Near Earth Object Web Service (api.nasa.gov). "
               "El diámetro es el promedio del rango estimado por la NASA.")


if __name__ == "__main__":
    main()
