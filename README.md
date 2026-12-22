# bc2026

Comunicados y minutas de política monetaria publicados entre enero y diciembre de 2026 por dos bancos centrales latinoamericanos.

## Estructura

```
banrep/   Banco de la República (Colombia)
  comunicados/   8 comunicados de decisión de tasa
  minutas/       7 minutas de la Junta Directiva
  otros/         9 comunicados adicionales de la Junta (Informe de Política Monetaria, reservas, meta de inflación, utilidades, ACO)
  indice_banrep_2026.csv

bcch/     Banco Central de Chile
  comunicados/   8 comunicados de Reunión de Política Monetaria (RPM)
  minutas/       8 minutas de RPM (incluye la de diciembre de 2025, publicada en enero de 2026)
  indice_bcch_2026.csv

banxico/   Banco de México
  minutas3.py    descarga y procesa las minutas de Banxico y arma la lámina "Panel de seguimiento" (PDF 2×2)

fed/       Reserva Federal (FOMC)
  fomc_minutas.py   descarga las minutas del FOMC, mide el tono por tema y genera la lámina "Panorama de la Reserva Federal"

datos/
  Futuros_Peso_FUENTE.xlsx   Posiciones no comerciales en futuros del peso y del euro en el CME (número de contratos) y tipo de cambio, semanal
  Posicionamiento_especulativo_peso_-_16_dic_2026.pptx   Lámina sobre el posicionamiento especulativo en el peso mexicano al 16 de diciembre de 2026

reuniones/   PDF de la reunión diaria de indicadores del equipo de Análisis Económico
  plantilla/     generador (generar_reunion.py), README con el formato del JSON, ejemplos, fuentes y logotipos
  datos/         JSON con los datos de cada día
  reunion-2026-12-21-muestra.pdf   muestra del formato aprobado
  reunion-2026-12-22.pdf           reunión del martes 22 de diciembre de 2026
```

Los archivos se nombran `AAAA-MM-DD_descripcion.pdf`. En el Banco de la República la fecha es la de publicación. En el Banco Central de Chile es la fecha de la reunión. Cada índice CSV tiene la fecha, el tipo de documento, la ruta del archivo y la URL original.

## Fuentes

- Banco de la República: https://www.banrep.gov.co/es/comunicados-junta
- Banco Central de Chile: https://www.bcentral.cl/es/areas/politica-monetaria/reunion-de-politica-monetaria-rpm/documentacion-rpm

Pendientes al 20 de diciembre de 2026: las minutas de la reunión de diciembre de ambos bancos.

## Panel de seguimiento de Banxico

`banxico/minutas3.py` lee las minutas de política monetaria de Banxico y genera la lámina `00_resumen_bdem.pdf`. Busca los PDF en `banxico/datos/pdf/` y guarda los resultados en `banxico/datos/salida/`.

```
python banxico/minutas3.py                      # procesa los PDF y genera las gráficas
python banxico/minutas3.py todo --desde 2024    # además descarga las minutas del sitio de Banxico
```

La variable `PANEL`, al inicio del archivo, elige la lámina:

- `"posturas"`: decisiones y votos, postura por miembro, voz oficial y temas por miembro.
- `"consenso"`: decisiones y votos, división de la Junta, consenso por tema y balance de riesgos.

El primer comentario de la sección de Política Monetaria se asigna siempre a la gobernadora; los demás miembros se asignan por posición, salvo que se llene `POSICIONES_MANUALES` con una minuta semilla.

Requiere: `pymupdf`, `requests`, `beautifulsoup4`, `pandas`, `openpyxl`, `numpy`, `scipy`, `scikit-learn` y `matplotlib`.

## Panorama de la Reserva Federal

`fed/fomc_minutas.py` descarga las minutas del FOMC en HTML, las divide por sección (staff, participantes, acciones de política) y clasifica cada cláusula por tema (inflación, mercado laboral, actividad, estabilidad financiera y política monetaria). Usa los cuantificadores de la Fed ("a few", "several", "most"...) para estimar qué proporción del comité sostiene cada postura. Por defecto procesa 2025 y 2026.

```
python fed/fomc_minutas.py                      # descarga y procesa 2025 y 2026
python fed/fomc_minutas.py --anio 2026          # uno o varios años
python fed/fomc_minutas.py --solo-local         # usa los HTML ya descargados en minutas_html/
python fed/fomc_minutas.py --desde-excel salida_fomc/comparativo_minutas_fomc.xlsx   # regenera sin descargar
```

Genera en `salida_fomc/` un Excel (decisiones, índice por tema, posturas, oraciones con evidencia), CSV, un HTML con los cambios palabra por palabra entre comunicados y ocho PNG: la lámina resumen (tasa y disidentes, balance de posturas, motores de la narrativa, inflación vs tono), el mapa de calor por tema, datos vs tono, balance de riesgos del staff, motores de la narrativa y el lenguaje del comunicado. Los hitos anotados, las frases del comunicado y los motores se editan en `HITOS`, `FRASES_COMUNICADO` y `MOTORES`.

Requiere: `requests`, `beautifulsoup4`, `pandas`, `matplotlib` y `openpyxl` (opcional: `anthropic` para `--llm`).
