# Aves migratorias que llegan a República Dominicana

[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/aves_migratorias/blob/main/aves_migratorias_rd.ipynb)

Mapa animado de estelas, semana a semana, de aves migratorias que pasan el invierno en La Española. Cada línea es un ave que viaja de una semana a la siguiente, y las zonas brillantes son donde hay muchos registros. Sale en MP4 (vertical u horizontal) o en GIF.

![Prueba con datos sintéticos](ejemplos/prueba_bicknell_sintetico.gif)

*La animación de ejemplo usa datos sintéticos, solo para mostrar el estilo. En Colab se usan registros reales de GBIF.*

## Cómo usarlo

1. Abre el cuaderno con el botón **Abrir en Colab**.
2. Corre las celdas 1, 2 y 3 en orden (Entorno de ejecución → Ejecutar todo).
3. En el panel elige la especie, los años, el formato, las capas y la salida (MP4, GIF o los dos).
4. Haz primero la **vista previa** (3 fotogramas) y luego **Generar video**. Las salidas quedan en `/content/aves_migratorias/` y se descargan solas.

## Especies del panel

| Nombre en el mapa | Nombre científico | Nombre en inglés |
|---|---|---|
| Zorzal de Bicknell | *Catharus bicknelli* | Bicknell's Thrush |
| Reinita azul | *Setophaga caerulescens* | Black-throated Blue Warbler |
| Candelita | *Setophaga ruticilla* | American Redstart |
| Pegapalo | *Mniotilta varia* | Black-and-white Warbler |
| Reinita tigrina | *Setophaga tigrina* | Cape May Warbler |
| Reinita galana | *Setophaga discolor* | Prairie Warbler |
| Reinita palmar | *Setophaga palmarum* | Palm Warbler |
| Pizpita dorada | *Seiurus aurocapilla* | Ovenbird |
| Reinita pechidorada | *Setophaga americana* | Northern Parula |
| Reinita de Swainson | *Limnothlypis swainsonii* | Swainson's Warbler |

También puedes escribir cualquier otra especie por su nombre científico.

## Capas

Pueblos y ciudades, picos (con la altura leída del DEM Copernicus GLO-90), montañas, ríos, fronteras y nombres de mares.

## Cómo se calcula

- Se descargan registros de la especie desde la API de GBIF (sin clave): una consulta por año y semana, con una página tomada al azar entre los primeros miles de registros, varias consultas a la vez y reintentos. Lo descargado se guarda por partes en `/content/aves_migratorias/partes/`, así que si se corta, al volver a correr solo baja lo que falta.
- Los registros se agrupan por semana del año, se suavizan en el espacio y en el tiempo, y cada semana se normaliza para que el total de aves sea el mismo.
- Las aves dibujadas pasan de una semana a la siguiente con un transporte óptimo (Sinkhorn) entre las dos densidades.

Es una animación de dónde se registra la especie, no un seguimiento por GPS: el brillo también refleja dónde hay más observadores.

## Fuentes y licencias

- **Registros:** GBIF.org (eBird y otros conjuntos), con licencias CC0, CC BY y CC BY-NC según el registro. Para una publicación, conviene crear en GBIF un *derived dataset* con DOI a partir de los conjuntos usados.
- **Fondo:** NASA Blue Marble (dominio público).
- **Costas, fronteras y ríos:** GSHHG, incluidos en `basemap-data`.
- **Alturas de los picos:** Copernicus DEM GLO-90 (© DLR e.V. 2010–2014 y © Airbus Defence and Space GmbH 2014–2018, distribuido por ESA y AWS Open Data).
- **Foto de la tarjeta:** iNaturalist, solo con licencia abierta y con su crédito.
- **Tipografía:** Fira Sans (SIL Open Font License).

## Créditos

@elisaurysuárez | Inspirado en Milos Popovic
