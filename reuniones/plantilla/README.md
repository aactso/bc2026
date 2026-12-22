# Reunión diaria de indicadores — generador del PDF

Genera el PDF de la reunión diaria del equipo de Análisis Económico con la identidad Valmex
(Navy `#00205C`, Sky `#41BBC9`, plecas Navy con borde Sky, pie con línea Sky, logotipo y fuente).
Estilo aprobado por Ale el 21-dic-2026 (muestra: `../reunion-2026-12-21-muestra.pdf`).

## Cómo correrlo

```
python3 -m pip install reportlab        # solo si falta
python3 generar_reunion.py datos.json [salida.pdf]
```

- **Entrada:** un archivo JSON con los datos del día (formato abajo). Ejemplos en `ejemplos/`:
  - `2026-12-21.json`: día ligero real (CFNAI de noviembre), con tarjetas de cifras y gráfica.
  - `ejemplo-dia-cargado-2026-12-23.json`: día con 12 publicaciones agrupadas por país y lectura por tema.
- **Salida:** un PDF tamaño carta. Si no se indica `salida.pdf`, se guarda en
  `/mnt/project-files/reuniones/reunion-AAAA-MM-DD.pdf`. El contenido fluye solo a las páginas que hagan falta;
  encabezado y pie se repiten en cada página.
- **Fuente tipográfica:** usa Century Gothic si está instalada; si no, Carlito (incluida en `assets/fonts`).
- **Dependencias:** solo `reportlab`. Los logotipos (`assets/logos`, del repositorio vlmxidentidad) se dibujan sin librerías extra.

## Formato del JSON

```jsonc
{
  "fecha": "2026-12-21",                 // ISO; el encabezado la escribe como "Lunes 21 de diciembre de 2026"
  "titulo": "Reunión diaria de indicadores",   // opcional
  "etiqueta": "EJEMPLO DE FORMATO ...",  // opcional: franja amarilla bajo el encabezado
  "mensaje": "Una línea con la idea central del día.",
  "publicaciones": [                     // tabla "Publicaciones del día"
    {"grupo": "México"},                 // opcional: fila separadora; si hay grupos, se omite la columna País
    {"pais": "EE.UU.", "indicador": "...", "periodo": "Nov",
     "observado": "-0.15", "estimado": "0.00", "anterior": "0.00",
     "anterior_nota": "rev. desde -0.06",   // opcional, texto pequeño bajo "Anterior"
     "sorpresa": "-0.15 pts"}               // opcional: si falta, se calcula observado − estimado
                                            // (pp si el dato lleva %, "mil", "mdd" o "pts")
  ],
  "nota_tabla": "...",                   // opcional, nota al pie de la tabla
  "temas": [                             // un tema = Lectura del dato; varios = Lectura por tema
    {
      "nombre": "Inflación",             // opcional (omitir en días con un solo dato)
      "subtitulo": "INPC · PCE",         // opcional
      "indicadores": [                   // un bloque por indicador: máx. ~60 palabras con cifras
        {"titulo": "México | INPC, 1a quincena de diciembre", "texto": "..."}
      ],
      "interpretacion": "~100 palabras sin cifras: señal vs. ruido e implicaciones.",
      "kpis": [{"etiqueta": "CFNAI", "valor": "-0.15", "nota": "Oct: 0.00"}],   // opcional, columna derecha
      "grafica": { ... },                // opcional, columna derecha (ver abajo)
      "correlaciones": { ... }           // tabla de correlaciones del tema (ver abajo); se pide en cada entrega
    }
  ],
  "correlaciones": { ... },              // opcional: una sola tabla para todo el día, en lugar de una por tema
  "siguiente": {                         // tabla "Lo que sigue" (publicaciones del siguiente día hábil)
    "titulo": "Lo que sigue: martes 22 de diciembre",
    "publicaciones": [{"pais": "EE.UU.", "indicador": "...", "periodo": "Dic",
                       "anterior": "103.3", "estimado": "101.5", "hora": "9:00"}]
  },
  "reunion": {"cuando": "para mañana", "hora": "9:30 h", "nota": "..."},   // la hora va a la derecha de la pleca
                                         // "Lo que sigue" y la nota en una línea debajo; sin "siguiente", va en una banda
  "fuente": "Fuente: Valmex con información de ..."                         // pie de página
}
```

Los signos `-` se convierten en `−` tipográfico. Los valores `null`, `""` o `"—"` se muestran como `—`.
`"pendiente": true` en un tema o indicador pone su texto en gris itálico (para plantillas o datos por publicar).

### Gráficas (`grafica`)

- `"tipo": "barras_h"` — barras horizontales agrupadas por categoría (p. ej. contribuciones del mes vs. el anterior):
  `{"tipo":"barras_h","titulo":"...","unidad":"...","categorias":["Producción","Empleo"],
    "series":[{"nombre":"Noviembre","valores":[-0.12,-0.02]},{"nombre":"Octubre","valores":[-0.05,0.07]}]}`
  Un salto de línea `\n` en una categoría la parte en dos renglones.
- `"tipo": "linea"` o `"columnas"` — serie de tiempo:
  `{"tipo":"linea","titulo":"...","unidad":"Var. % anual","etiquetas":["Ene","Feb",...],
    "series":[{"nombre":"INPC","valores":[3.6,3.8,null,...]},{"nombre":"Objetivo","valores":[3,3,...],"punteada":true}]}`
- Colores por orden de marca: Navy → Sky → Gris (se puede forzar con `"color": "#41BBC9"` por serie).

### Correlaciones (`correlaciones`) — en cada entrega (pedido de Ale, 22-dic-2026)

Por cada indicador publicado en el día, el coeficiente de correlación de sus variaciones contra 2 a 4 variables que
informa para el panorama:

- **México:** IGAE o PIB, INPC general/subyacente, tasa objetivo de Banxico o TIIE.
- **EE.UU.:** PCE o consumo real, nómina no agrícola, CPI/PCE subyacente, fondos federales o bono del Tesoro a 2 años.
- **Ventana:** últimos 5 años de datos mensuales (trimestrales si la serie solo existe así), de fuentes oficiales
  (INEGI, Banxico SIE, FRED/BEA/BLS). Ventana, frecuencia, número de observaciones y fuentes van en `nota`.
- Una cifra que no se pudo calcular va con `"r": null` y se muestra como «n.d.» (o el texto de `texto_nd`). **Nunca se estima.**

```jsonc
"correlaciones": {
  "titulo": "Correlaciones con variables del panorama",   // opcional (este es el título por defecto)
  "filas": [                                              // una fila por indicador del tema
    {"indicador": "CFNAI (nivel)",
     "variables": [                                       // de 1 a 4
       {"nombre": "PIB real EE.UU., var. trim. anualizada", "r": 0.71},
       {"nombre": "Nómina no agrícola, var. mensual", "r": 0.38, "rezago": "rezago 1 mes"},  // rezago opcional
       {"nombre": "Bono del Tesoro 2 años, cambio mensual", "r": null, "texto_nd": "n.d."}
     ]}
  ],
  "nota": "Pearson, dic-2021 a nov-2026: 60 obs. mensuales. Fuente: Valmex con información de ..."
}
```

Cada celda se sombrea según el signo y la fuerza de la correlación: Navy si es positiva, rojo de marca si es negativa,
más intensa cuanto mayor sea |r|. Si el tema lleva `kpis` o `grafica`, la tabla va bajo la interpretación, en la
columna izquierda, con dos variables por renglón; si no, ocupa todo el ancho, con una fila por indicador. El tema y su
tabla se mantienen juntos en la misma página. En los ejemplos los coeficientes aparecen como «por calcular» porque
aún no se han computado: cada entrega real debe calcularlos con datos oficiales.

Recomendación: usar `kpis` y `grafica` en días ligeros o en temas cortos; la columna izquierda de un tema con columna
derecha no se divide entre páginas.

## Reglas de contenido (formato de Ale)

- Por indicador, máximo ~60 palabras: indicador, periodo, valor observado, variación mensual/anual, comparación con el
  periodo previo y el consenso (sorpresas cuantificadas en pp o pb) y solo los componentes que explican el resultado.
- Por tema, un párrafo de ~100 palabras **sin cifras**: señal vs. ruido, lectura económica e implicaciones
  (Banxico/Fed, crecimiento, trayectoria de inflación), proporcional a la magnitud del movimiento.
- Español institucional formal. Toda cifra observada se verifica en la fuente oficial; nunca se inventa un dato.
- Estimados y datos previos: del calendario semanal Valmex (`/mnt/project-files/calendario/`).
