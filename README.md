# shadowlamp

Genera las **4 paredes (STL)** de una *lámpara de sombra*: una caja con un LED puntual en el centro cuyas
paredes tienen el borde superior recortado de modo que, colgada de una pared, proyecta la silueta de un
personaje en tamaño grande (el efecto de las lámparas tipo "shadow art").

A partir de una silueta (PNG) calcula la forma exacta de cada pared por óptica geométrica, la valida
trazando rayos sobre las mallas generadas y exporta STL listos para imprimir.

## Cómo funciona

- La luz sale de un punto, el **LED**, en `(0, 0, L)`, con la pared en `z = 0`: `L` es la distancia del LED a la
  pared. Los rayos son rectas.
- Las 4 láminas (3 mm de espesor) rodean al LED. Un rayo que pasa **por encima** del borde de una lámina
  ilumina la pared de la habitación; uno que choca con la lámina deja **sombra**.
- Un punto `P` de la lámina es **sólido** si el rayo LED → `P` aterriza, sobre la pared, dentro de la silueta:
  `Q = (Px, Py) · L / (L − Pz)`. De ahí sale la altura del borde, el bisel (superficie reglada por rectas desde
  el LED) y las ventanas internas. No hay casos especiales.
- Para una dirección dada, la altura necesaria del borde es `h = L · (1 − r / ρ)`, con `r` la distancia
  horizontal LED → lámina y `ρ` la distancia horizontal LED → borde de la silueta en la pared.
- **División en sectores:** las diagonales del LED hacia las esquinas de la caja reparten la silueta entre
  las 4 paredes (una **X**, no una cruz). Con la caja de referencia, el ángulo de esquina es `atan(72/57) = 51,6°`:
  la pared superior y la inferior cubren 77° cada una; la izquierda y la derecha, 103°.

![plantilla de sectores](docs/images/plantilla_sectores.png)

Más detalle, deducciones y lo aprendido durante la validación en [`docs/METODO.md`](docs/METODO.md).

## Clasificación y reparación de siluetas

Antes de generar, cada silueta se clasifica:

| Categoría | Qué significa | Qué hace el programa |
|---|---|---|
| **Lista para generar** | sin piezas sueltas | genera el STL |
| **Reparable** | pocas islas | agrega puentes, **avisa que la imagen se modificó** y guarda `silueta_modificada.png` y `cambios.png` |
| **No apta** | gran parte del dibujo no tiene apoyo (p. ej. escudos) | no genera (`--force` para hacerlo igual) |

La lámpara desenrollada (perímetro × altura) es una deformación continua de la imagen, así que las piezas en el aire se
detectan en 2D sin generar mallas. Con el LED automático, si la posición habitual da problemas se busca otra mejor.
Los límites están al principio de `shadowlamp/classify.py`. La categoría depende del tamaño de la sombra, la altura del
LED, la altura de la base y la forma de la lámpara. Con `--base-height`, la franja maciza sirve de apoyo, y el LED
automático busca además la posición en la que la base tape menos zonas claras.

```bash
shadowlamp classify siluetas/*.png --out revision     # solo clasificar
shadowlamp generate leon.png --out salida --height-cm 60 [--force | --no-check]
```

## Lámpara circular y espesor de pared

Además de la caja de 4 paredes, se puede generar una **lámpara circular de una sola pieza**: un anillo centrado en el LED,
con el borde superior recortado por la misma óptica. El criterio es idéntico (un punto es sólido si el rayo LED → punto cae
dentro de la silueta); solo cambia la geometría, y la altura necesaria pasa a ser `h = L · (1 − R / ρ)` con el **mismo `R`
en todas las direcciones**, sin sectores.

- **Forma:** `--shape circle` (CLI) o «Circular» en la app. `--radius` es el radio **interior** en mm (por defecto 50).
- **Espesor de pared:** `--thickness` en mm (por defecto 2; admite de 0,4 a 20). Vale para la caja **y** para el anillo.
  La cara interior queda fija y el material crece hacia afuera, así que el espacio libre para el LED y la sombra
  proyectada **no cambian** con el espesor (medido: IoU 0,997 entre 1,4 mm y 8 mm). Por debajo de 1,2 mm avisa de que la
  pared quedará frágil.
- **Salida:** `Lampara circular.STL` (el anillo, una sola pieza cerrada), `Lampara circular con base.STL`, `Base.STL`,
  `Lampara circular vista.png` y `simulacion.png`.

```bash
shadowlamp generate leon.png --out salida --shape circle --radius 50 --thickness 1.4 --height-cm 60 --preview
shadowlamp generate leon.png --out salida --thickness 2          # caja de 4 paredes con 2 mm de espesor
```

Cosas a tener en cuenta con el anillo: la parte de la silueta más cercana al eje (a menos de `R` sobre la pared) queda
tapada por la propia lámpara; un radio mayor deja pasar más altura útil pero hace la pieza más grande; y todo lo de
«detrás de huecos» (piezas flotantes) funciona igual que en la caja.

## Base (placa + poste roscado del LED)

Por defecto también se genera la **base** sobre la que se montan las paredes: una placa de 1 mm con un poste de Ø20 mm y
45 mm de alto, con hueco roscado (M10, 6 mm) en la punta para el soporte del LED, y un agujero de 10 × 16 mm para el cable.
El poste y el agujero salen de tu STL de base (`shadowlamp/assets/`, extraídos con `tools/extraer_base.py`); la placa se
hace a la medida de la lámpara, así que sirve con cualquier espesor de pared y también para la forma circular. Con la caja
de 3 mm (la de referencia) reproduce el STL original (diferencia de 0,01 mm³).

- El eje del poste es el eje del LED, y la base se exporta como la tuya: de z = 0 a z = 45 mm. Las paredes y la
  lámpara completa también salen apoyadas en z = 0 (internamente arrancan en z = 10, el plano de apoyo en la pared;
  al exportar solo se desplaza todo 10 mm hacia abajo, la geometría no cambia).
- En la lámpara circular el agujero del cable se coloca a la misma distancia de la pared que en la caja (13,6 mm); si el
  radio es menor que ~38 mm no cabe y se omite (con aviso).
- `--no-base` la desactiva. En la app es la casilla «Incluir la base».

## Altura de la base y torre porta LED

Todas estas medidas son en mm **desde la pared** (la cara trasera de la base):

| Opción | Qué hace | Por defecto |
|---|---|---|
| `--base-height` | Alto de la base o caja que va dentro de las paredes. Hasta ahí las paredes quedan macizas (borde biselado hacia el LED) y la silueta solo se recorta por encima. | 0 |
| `--led-height` | Altura del punto de luz (el LED encendido, no la punta del tubo). | 85,5 |
| `--wall-height` | Tope de altura de las paredes. | automático |
| `--tower-height` | Alto de la torre porta LED de `Base.STL`. Se estira el tramo liso: el pie y la rosca no cambian. | 45 |

Si venís de una versión anterior: `--led-height` se daba 10 mm más alto (95,5 era un LED a 85,5 mm de la pared). Restá 10 a los valores que tengas guardados. `--max-height` se reemplazó por `--wall-height` (también 10 menos).

Si la base tapa zonas que la silueta quiere iluminadas (más de 0,5 cm²), el programa recomienda un `--led-height`, `--wall-height` y `--tower-height` que las liberan. No los aplica solo: hay que volver a generar (en la app, botón «Aplicar alturas recomendadas»). Lo que libera la zona es subir el punto de luz; las paredes y la torre acompañan.

```
python -m shadowlamp generate silueta.png --height-cm 77 --thickness 3 --base-height 27.7
```

El programa no modela la caja de la electrónica: solo deja libre de recortes su altura.

### Elegir el tipo de base

| Base | Línea de comandos | En la app | Todo en un solo STL |
|---|---|---|---|
| Placa de 1 mm con poste roscado (por defecto) | `--base-type placa` | «Placa con poste» | `Caja ensamblada con base.STL` |
| Cajón para pilas y electrónica | `--base-type cajon` | «Cajón para pilas y electrónica» | `Caja ensamblada con cajon.STL` |

```bash
shadowlamp generate silueta.png --height-cm 77                                      # placa
shadowlamp generate silueta.png --height-cm 77 --base-type cajon                    # cajón incluido
shadowlamp generate silueta.png --height-cm 77 --drawer mi_cajon.stl                # otro cajón de 120 x 150
```

Con cajón las paredes son de 3 mm, arrancan sobre su cara superior (27 mm) y el poste (71 mm) es el del propio cajón;
el STL del cajón no se modifica y no se genera `Base.STL`. Hoy el cajón incluido no trae rosca en el poste (es un
agujero liso de 8,5 mm de diámetro y 6 mm de fondo) ni paso para subir el cable por el poste, y uno de sus extremos
está cerrado por una tapa de solo 0,2 mm. La cara que apoya en la pared tiene una abertura de unos 9,6 x 16 mm.

Para imprimir en una pieza con la espalda del cajón sobre la cama, el techo del cajón necesita soportes; se sacan por
el extremo abierto.

## Calidad de la geometría

- **Uniones y aristas.** Cada pared se recorta con una caja exacta (booleana), así las caras son planos y las esquinas
  verticales son segmentos rectos completos. Marching cubes por sí solo deja chaflanes de hasta ~0,35 mm en las aristas
  (la superficie cae justo sobre nodos de la grilla), que se veían como ranuras en cada unión entre paredes.
- **Curvas en Z.** El escalonado venía de los píxeles de la silueta: cerca del LED un píxel equivale a más de 0,5 mm de
  altura. Ahora el borde se calcula con distancia sub-píxel (`signed_distance(..., subpixel=1.5)`), lo que reduce el error
  respecto de la forma suave real de 0,063 a 0,035 mm (RMS) y la rugosidad a menos de la mitad. Además se corrigió un sesgo
  de −0,2 mm en la altura del borde con la calidad «Rápida».

## Instalación

```bash
pip install -e .
# o: pip install -r requirements.txt
```

Requiere Python ≥ 3.10. `embreex` acelera mucho el trazado de rayos (hay ruedas para Linux, macOS y Windows).

## Aplicación con interfaz (sin tocar la línea de comandos)

```bash
pip install -e .
shadowlamp app          # abre la interfaz en tu navegador (también: python run_app.py)
```

Cargás el PNG, ponés el **alto (o ancho) de la sombra**, la **altura del LED** y probás posiciones:

- **Forma y espesor:** caja de 4 paredes o lámpara circular (radio interior), y el espesor de pared en mm.
- **Giro y espejado** de la silueta, con vista previa en vivo sobre la pared: se ven el LED, la huella de la lámpara
  (12 × 15 cm), los sectores de cada pared, lo que queda detrás de huecos (naranja, serían piezas flotantes) y lo que
  pide paredes más altas que el tope (rojo).
- **Punto focal** automático o a mano (clic sobre la vista previa).
- **Probar giros automáticamente**: evalúa giros de 15° en 15° y los ordena por cuánto de la silueta ve el LED.
- **Generar STL** en calidad *Rápida* (~10 s, para probar) o *Final* (~2 min, para imprimir). Guarda todo en
  `~/ShadowLamp/<nombre>_<fecha>/` (caja ensamblada, paredes, simulación, `parametros.txt`) y ofrece un ZIP.

El servidor corre solo en tu computadora (127.0.0.1); nada sale a internet.

### Ejecutable (doble clic, sin instalar Python)

**Windows, más fácil:** hacé doble clic en `Iniciar ShadowLamp.bat`. La primera vez crea un entorno e instala las
dependencias (necesita Python 3.11 o 3.12 y internet; unos minutos); después arranca enseguida. Si al lado hay un
`ShadowLamp.exe` compilado, usa ese y no necesita Python.

El ejecutable hay que compilarlo en cada sistema operativo. Dos caminos:

1. **GitHub Actions** (recomendado): en la pestaña *Actions* del repo, ejecutá *Ejecutables* ("Run workflow") o subí un tag
   `v0.2.0`. Genera `ShadowLamp-Windows.zip`, `ShadowLamp-macOS.zip` y `ShadowLamp-Linux.zip` como artefactos
   (y los adjunta a la release si fue por tag). Descomprimí y abrí `ShadowLamp.exe`.
2. **Local**: `pip install -r requirements.txt pyinstaller && python packaging/build_exe.py` →
   `dist/ShadowLamp/`.

Al abrirlo muestra una ventana de consola (es el servidor; cerrarla termina el programa) y abre el navegador.
Como el ejecutable no está firmado, Windows SmartScreen o macOS Gatekeeper pueden pedir confirmación la primera vez.

## Uso (línea de comandos)

```bash
# 1) generar la caja desde una silueta (negra sobre fondo claro, o con transparencia);
#    --rotate 20 gira 20° antihorario, --flip espeja
shadowlamp generate leon.png --out salida --led-height 85.5 --height-cm 60 --rotate 20 --preview

# 2) simular la sombra de unas paredes STL cualesquiera
shadowlamp simulate salida --led-height 85.5 --out simulacion.png

# 3) plantilla en blanco con los 4 sectores
shadowlamp template --out plantilla.png

# 4) calibrar altura del LED y escala contra un juego de paredes de referencia
shadowlamp calibrate paredes_referencia.stl silueta_de_diseno.png --led-min 83 --led-max 88
```

`generate` hace, en orden: busca el punto focal (o usá `--focal x,y`), convierte el tamaño pedido sobre la
pared real a la escala de cálculo, sube el tope de altura de pared si la figura lo necesita (por pasos de
0,5 mm, hasta LED − 6 mm; fijalo con `--wall-height`), avisa si tiene partes detrás de huecos, genera y limpia
las mallas (fragmentos, no-manifold, decimado), **ensambla la caja** y, con `--preview`, simula la sombra de la
caja ensamblada y la compara con la silueta.

### Salida

| Archivo | Qué es |
|---|---|
| `Caja ensamblada.STL` | las 4 paredes unidas en un solo sólido cerrado, en coordenadas de la caja (120 × 150 mm con 3 mm de pared, apoyada en z = 0) |
| `Caja ensamblada con base.STL` | lo mismo con la base ya unida (un solo sólido cerrado, lista para imprimir) |
| `Base.STL` | solo la base: placa de 1 mm + poste con rosca para el LED |
| `Lampara circular.STL` | con `--shape circle`: el anillo completo en una sola pieza (reemplaza a la caja y a las 4 paredes) |
| `Pared izquierda/derecha/superior/inferior.STL` | las mismas paredes por separado, por si querés imprimirlas aparte o armarlas con tu caja |
| `Caja ensamblada vista.png` | dos vistas de la caja |
| `simulacion.png` | sombra simulada sobre la caja ensamblada (con `--preview`) |
| `Opcional/` | piezas **flotantes**: cuerpos que no apoyan en la base ni se unen a nada (no se pueden imprimir en el aire). Quedan en su posición para pegarlas a mano. `--keep-floating` las deja en la caja; `--no-box` omite todo el ensamblado |

Una pieza cuenta como flotante si el cuerpo fusionado que la contiene no toca la base. Una pieza que cuelga de
una esquina, unida a otra pared por una zona pequeña, **sí** queda en la caja: revisá en la vista previa los
salientes que cuelguen sobre vacío, porque van a necesitar soporte.

### Requisitos de la silueta

- Una sola mancha sólida. Los huecos interiores se resuelven como ventanas en la pared, pero los detalles
  finos pueden no ser imprimibles.
- Idealmente **"estrellada"** desde el LED: cada rayo que sale del punto focal corta el contorno una vez.
  Una melena en rayos, una figura de frente o un personaje sentado funcionan bien; una cola enroscada, no.
  Lo que quede detrás de un hueco radial sale como **pieza flotante** (el programa las lista con su volumen).
- La silueta es lo único que define la forma: si querés pasto, base o marco, dibujalos en la imagen.

## Resultados de validación

Contra las paredes de un modelo comercial de referencia (lámpara de Zoro, de terceros; **no está en este repo**),
con el LED calibrado a **85,5 mm de la pared**:

| Prueba | Izq. | Der. | Sup. | Inf. |
|---|---|---|---|---|
| Entrada = sombra exacta del modelo de referencia | 99,2 % | 99,3 % | 99,2 % | 99,2 % |
| Entrada = silueta PNG dibujada aparte | 95,4 % | 95,1 % | 95,1 % | 74,4 % |

Coincidencia de material en un corte a mitad de espesor (a 25 mm de la pared o más). La diferencia de espesor es de 0,01 mm con
la entrada exacta. En la segunda fila, la pared inferior baja porque el modelo de referencia agrega una cúpula
de pasto que la silueta dibujada no tiene. La sombra de las paredes generadas reproduce la silueta con un
IoU de 0,992.

## Límites conocidos

- **La altura del LED manda.** Pasar de 78 a 85,5 mm cambia la figura entera. Hay que medir la altura del
  **punto luminoso**, no la del tubo que lo sostiene. `calibrate` la estima contra un modelo conocido, y una
  medida del tamaño real de la sombra la afina (1 mm de LED ≈ 3,5 cm de alto de sombra en la caja de referencia).
- **Amplificación de errores.** Un milímetro de error en la altura de una pared se vuelve decenas de milímetros
  en los bordes lejanos de la sombra. Imprimí con capas finas.
- **Tamaño máximo.** Con paredes de hasta 74 mm y el LED a 85,5 mm, el radio de la sombra llega a ~42 cm en
  los sectores laterales y ~54 cm arriba y abajo.
- **Óptica ideal.** El LED real no es un punto perfecto: espere algo de penumbra en los bordes.
- **Sin prueba de impresión todavía:** todo está validado contra el modelo de referencia, no contra una pieza impresa.

## Estructura

```
shadowlamp/
  base.py       base: placa a medida + poste roscado y agujero del cable (recursos en assets/)
  solids.py     booleanas exactas (manifold3d): recorte de las paredes a su caja y unión con la base
  geometry.py   constantes de la caja, espesor/forma de la lámpara y conversión de escalas (pared real <-> plano z = 0)
  generate.py   silueta -> campo escalar -> marching cubes -> limpieza -> paredes (láminas planas o anillo)
  assemble.py   unión de las 4 paredes en una caja y separación de piezas flotantes
  render.py     vista de la caja ensamblada
  simulate.py   trazado de rayos sobre mallas STL (vista previa de la sombra)
  compare.py    comparación pared a pared contra un modelo de referencia
  calibrate.py  ajuste de L, escala y punto focal contra paredes conocidas
  template.py   plantilla de sectores
  pipeline.py   plan (tamaño, foco, viabilidad) + construcción de la caja; lo usan la CLI y la app
  transform.py  giro / espejado de la silueta
  app/          servidor local + interfaz web (vista previa, giros, generar)
  cli.py        línea de comandos
tests/          pruebas con una silueta sintética (no usan modelos de terceros)
docs/METODO.md  método, derivaciones y registro de la validación
```

```bash
pytest -q
```
