# Guía de fabricación · Gengar V2

Esta versión usa dos piezas impresas. La cara de Gengar, las seis volutas y el marco doble están grabados en el cajón: no son texturas del render ni piezas aparte.

## Qué imprimir

| Archivo | Función |
| --- | --- |
| `01 - Paredes V2 y placa para colgar.stl` | Carcasa de 126 × 156 mm, cuatro paredes de 3 mm, placa trasera de 1 mm y ojo para colgar. |
| `02 - Gengar V2 - CAJON con SEIS VOLUTAS y MARCO DOBLE.stl` | Cajón de 119,7 × 149,7 mm, pilar hueco, abertura de interruptor y grabado completo. |

Importá ambos STL en **milímetros y al 100 %**, sin ajustar su escala. No cargues el STL de `Fuentes` en el laminador: es el cuerpo de partida del CAD.

1. **Carcasa:** apoyá la placa de 1 mm sobre la cama, abertura hacia arriba. Revisá las primeras capas, el ojo para colgar y el puente de la ventana del interruptor en la vista por capas.
2. **Cajón:** probá apoyarlo sobre una de las dos bocas del alojamiento, con la otra hacia arriba. Así evitás puentear toda la tapa del alojamiento, pero el pilar queda horizontal y necesita soporte localizado y removible. No obstruyas el pasacables ni marques la cara grabada. Compará orientaciones en el laminador antes de imprimir.
3. **Grabado:** los trazos agregados tienen 1,4–1,6 mm de ancho y 0,60 mm de profundidad. Con una altura de capa de 0,20 mm, la vista por capas debería mostrar la diferencia de profundidad en la zona grabada, según la orientación. Si solo ves la cara, verificá que importaste el archivo que dice **SEIS VOLUTAS y MARCO DOBLE**. La comparativa en `Visuales` está medida sobre la malla.

## Cómo armarla y probar la sombra

- El interior de la carcasa mide **120 × 150 mm**. El cajón tiene **0,30 mm de holgura total por eje** (0,15 mm por lado si está centrado). Probá el encastre y ajustá el pie de elefante del laminador si hace falta. Verificá la retención del cajón y el tornillo antes de colgarla.
- El pilar no tiene rosca y el paso de cables nominal es de **Ø8,64 mm**. El alojamiento tiene **23 mm de altura libre** en el centro, sin contar cables ni fijaciones.
- El interruptor basculante tiene un recorte de **15,2 × 10,2 mm** en el cajón y una ventana de **22 × 14,8 mm** en la pared exterior. Medí tu interruptor antes de imprimir. Insertá el cajón primero y el interruptor desde el lateral después. Si retirás el cajón, sacá el interruptor primero. Usá el alojamiento para alimentación de baja tensión, no para conectar a la red eléctrica.
- Montá el LED en la **cara de la placa estrella que mira hacia la pared**. Su centro luminoso va a **87 mm de la pared**, aproximadamente **15 mm por delante de la boca del pilar**. No midas desde el borde de la plaquita ni apoyes el emisor al ras del pilar. La altura del emisor es clave para que se conserve el contorno proyectado.
- La sombra objetivo se configuró a **58,75 × 60 cm**. La simulación del conjunto mide aproximadamente **58,3 × 59,8 cm**. Las fotos generadas por IA son propuestas visuales; para evaluar escala y luz usá el render a escala de `Visuales` y los resultados del simulador.

## Cómo construirla desde cero en ShadowLamp

1. **Prepará la silueta.** Partí de una figura nítida, sin texto ni detalles interiores pequeños. Para Gengar se usó el contorno alfa de [PokéAPI Sprites](https://github.com/PokeAPI/sprites/blob/master/sprites/pokemon/other/official-artwork/94.png). La máscara final ya está en `Fuentes/Gengar - silueta.png`. No deformes la figura por separado en ancho y alto.
2. **Prepará la base.** El archivo editable es `base de lamparav2.f3d`, un nivel arriba de esta guía. Exportá el cuerpo visible desde Fusion como STL, en mm y con refinamiento alto. Hay una exportación ya preparada en `Fuentes/Fuente CAD - cajon original Fusion.stl`. El script centra el cajón, ajusta el paso de cables y el hueco del interruptor.
3. **Calculá la carcasa y la sombra.** El modo reproducible usa los scripts de esta versión, no la ventana general de ShadowLamp. Configurá primero tamaño de sombra, distancia del LED, grosor de pared y holgura. El zócalo de 27,7 mm del modelo produce una zona de sombra inevitable; ubicá el foco de modo que esa zona quede adentro de la silueta. Para calcular el perfil, en el plano de pared se proyecta cada punto desde el LED: aproximadamente `x_pared = x · 87 / (87 − z)` (igual para `y`, en mm y con `z=0` en la pared). La máscara determina qué rayos bloquea cada pared lateral.
4. **Grabá los motivos en el sólido.** Reservá el agujero del pilar y un margen alrededor de la placa. La cara de Gengar, seis volutas y marco se obtienen restando geometría del cajón, no dibujando líneas en una imagen. Los motivos nuevos dejan 1,4 mm nominales de material debajo. Guardá la carcasa sin modificar y exportá el cajón grabado como pieza separada.
5. **Validá antes de imprimir.** Comprobá que cada STL sea un solo sólido cerrado, que el cajón entre sin colisión, y que el cable tenga vía libre. Confirmá los motivos desde arriba o en capas. Volvé a simular con las dos piezas ensambladas; en Gengar, los nuevos grabados no cambiaron ningún píxel de la máscara de sombra de 1.000 × 1.000. Eso verifica la geometría digital, no una impresión física.

### Comandos de regeneración (PowerShell)

Desde la raíz de ShadowLamp, con las dependencias del proyecto instaladas en `.venv`. Los pasos se hacen en una carpeta nueva para no pisar las piezas listas para imprimir.

```powershell
$proyecto = (Get-Location).Path
$v2 = Join-Path $proyecto 'Gengar V2'
$python = Join-Path $proyecto '.venv\Scripts\python.exe'
$env:PYTHONPATH = $proyecto
$prueba = Join-Path $env:TEMP ('Gengar-V2-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $prueba | Out-Null

& $python (Join-Path $v2 'Herramientas\generar_v2.py') `
  --cad (Join-Path $v2 'Fuentes\Fuente CAD - cajon original Fusion.stl') `
  --mask (Join-Path $v2 'Fuentes\Gengar - silueta.png') `
  --out $prueba --led 87 --height 600 --pitch 0.20
if ($LASTEXITCODE -ne 0) { throw 'Falló la generación V2' }

Push-Location $prueba
try {
  & $python (Join-Path $v2 'Herramientas\grabar_volutas.py')
  if ($LASTEXITCODE -ne 0) { throw 'Falló el grabado' }
} finally { Pop-Location }
```

El par grabado queda en `$prueba\Motivos grabados`. En la carpeta activa `Gengar V2` quedan exclusivamente las dos piezas listas para imprimir, esta guía, las fuentes, los scripts y las visualizaciones finales.


### Visualización y comprobación

Para volver a generar las dos vistas, abrí la escena Blender guardada en `Visuales`, o corré `Herramientas/render_motivos.py` en Blender en modo fondo y pasale la carpeta `Visuales` tras `--`. El script lee los dos STL de la carpeta superior. La vista encendida se encuadra a escala y coloca el emisor en la parte trasera de la placa estrella. La vista de detalle muestra el grabado con iluminación rasante.

La secuencia de regeneración de esta guía fue probada: los dos STL regenerados resultaron idénticos a los archivos finales, byte por byte.

