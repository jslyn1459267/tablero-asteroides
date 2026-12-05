# ☄️ Asteroides que pasan cerca de la Tierra

Tablero en Streamlit que consume la API **NeoWs** de la NASA (Near Earth Object Web Service).
Cada registro es un asteroide en su día de máximo acercamiento a la Tierra, con su diámetro
estimado, su velocidad, la distancia a la que pasa y si la NASA lo clasifica como potencialmente peligroso.

- **API:** https://api.nasa.gov (llave gratis e inmediata, sin tarjeta)
- **Formato:** JSON
- **Columnas numéricas:** diámetro (m), velocidad (km/s), distancia (distancias lunares)
- **Fecha y categoría:** fecha de acercamiento; tamaño en 5 grupos
- **Volumen:** ~100 a 150 asteroides por semana; 4 semanas superan los 200 registros

## Cómo correrlo en tu equipo

1. Pide tu llave en https://api.nasa.gov (te llega al momento al correo).
2. Crea la carpeta `.streamlit/` y dentro el archivo `secrets.toml` con:
   ```toml
   nasa_token = "tu-llave-real"
   ```
   **Este archivo no se sube:** ya está en el `.gitignore`.
3. Instala y ejecuta:
   ```bash
   python -m venv venv
   source venv/bin/activate        # En Windows: venv\Scripts\activate
   pip install -r requirements.txt
   streamlit run app.py
   ```

## Cómo publicarlo

1. Antes de subir nada, ejecuta `git status`. **`.streamlit/secrets.toml` NO debe aparecer.**
2. Sube a un repositorio **público** solo: `app.py`, `requirements.txt`, `.gitignore`,
   `secrets.toml.ejemplo`, `README.md` y `.streamlit/config.toml`.
3. En https://share.streamlit.io: **Create app**. Elige el repositorio, la rama `main` y el archivo `app.py`.
4. En **Advanced settings → Secrets** (o después en **Settings → Secrets**) pega:
   ```toml
   nasa_token = "tu-llave-real"
   ```
5. Abre la liga `.streamlit.app` desde el celular **con datos móviles** (no wifi).

> Si alguna vez subiste el token, borrar el archivo no basta: queda en el historial.
> Genera una llave nueva en api.nasa.gov y actualiza Secrets.

## Qué hace el tablero

| Parte | Detalle |
|---|---|
| Controles | Periodo (define qué se pide a la API), tamaño, clasificación de peligro y distancia máxima |
| Indicadores | Asteroides en la vista, potencialmente peligrosos, paso más cercano y velocidad mediana |
| Distribución | Histograma del diámetro: ¿cómo se reparten los tamaños? ¿Hay gigantes? |
| Comparación | Distancia mediana de paso por grupo de tamaño: ¿cuál pasa más cerca? |
| Relación | Diámetro contra velocidad, con ρ de Spearman: ¿los grandes llegan más rápido? |
| Evolución | Asteroides por día: ¿cómo cambió el número de acercamientos? |
| Errores | Avisa si falta el token, si la API rechaza la llave (403), si se agotó el límite (429), si no hay conexión o si no hay datos |
| Caché | `consultar_semana()` usa `@st.cache_data`. Las semanas ya descargadas no se vuelven a pedir |

Los títulos de las gráficas se calculan con los datos de la vista, así que siempre dicen el hallazgo actual.
