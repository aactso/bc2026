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
