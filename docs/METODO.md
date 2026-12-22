# Método y registro de validación

> **Coordenadas de este documento.** Aquí `L` y las `z` están en coordenadas del modelo, con la pared en
> `z = 10`. La altura del punto de luz desde la pared es `L − 10`: el `L = 95,5` de abajo son **85,5 mm**.
> La línea de comandos y la aplicación piden y muestran solo la altura desde la pared.

## 1. Modelo físico

Fuente puntual en `(0, 0, L)` sobre el eje; la pared de la habitación es el plano `z = 0` para el cálculo.
La caja real apoya en `z = 10`: el plano `z = c` ve la sombra escalada por `(L − c)/L` respecto de `z = 0`,
así que la **forma** no cambia y solo cambia el tamaño absoluto. El código trabaja en `z = 0` y convierte con
`geometry.to_floor_scale(s_pared, L)`.

Un rayo del LED que cruza la lámina en el punto `P = (x, y, z)` aterriza en `Q = (x, y) · L / (L − z)`.

### Campo escalar
`f(P) = SD(Q(P))`, con `SD` la distancia con signo de la silueta (positiva dentro). El sólido de cada lámina es
`{ f ≥ 0 } ∩ lámina`, y la superficie se obtiene con marching cubes. Esto reproduce sin casos especiales:

- la **altura** del borde, `h = L (1 − r/ρ)`;
- el **bisel** del borde superior (más alto del lado del LED), que es la superficie reglada por las rectas desde el LED;
- las **ventanas** internas (zonas iluminadas dentro de la sombra);
- las **piezas flotantes** (sombra detrás de un hueco radial).

### Sectores
La pared que bloquea cada rayo depende solo de su acimut: las diagonales LED → esquina interior de la caja
(`±atan(b/a)` con `a = 57`, `b = 72`) separan las paredes. En el modelo de referencia, el 98,9 % de los píxeles de
sombra cae en el sector que predice esta regla.

### Sensibilidad
`dR/dh = R² / (L r)`. Con `L = 90`, `r = 60` y `R = 500`: 1 mm de error de altura ≈ 46 mm en la sombra.

## 2. Calibración de la altura del LED

La forma de la sombra depende mucho de `L`. Con la silueta de diseño y las paredes de referencia (ver `calibrate`):

| L (mm) | coincidencia de la parte alta |
|---|---|
| 95,0 | 87,5 % |
| 95,5 | 87,3 % |
| 96,0 | 84,7 % |
| 96,5 | 83,3 % |

(Con una silueta anterior, menos refinada, el ajuste daba 48 % a 88 mm y 83 % a 95,5 mm: la altura que se
había supuesto a partir del tubo, 88 mm, estaba claramente lejos.)

El óptimo está en 95–95,5 mm. Un dato independiente, el alto de la sombra medido en la pared (~6 veces la caja
de 150 mm), es compatible con 94–95,5 mm tomando la pared en `z = 10`:

| L (mm) | alto de la sombra / 150 mm (en z = 10) |
|---|---|
| 94,0 | 5,87 |
| 95,0 | 5,54 |
| 95,5 | 5,38 |
| 96,0 | 5,26 |

Las piezas de la lámpara (arandelas z 86–96 mm, cubierta del LED z 94–105 mm) también ubican el emisor cerca de 95 mm.

## 3. Errores que se corrigieron en el camino (para no repetirlos)

1. **Posición de las láminas.** Son láminas de 3 mm a `|x| = 57–60` y `|y| = 72–75`, no a 47,8 mm. Un valor de `r`
   equivocado deforma toda la proyección.
2. **Borde biselado.** Usar una sola altura por posición pierde el bisel, y con la amplificación de errores eso
   arruina los bordes lejanos. La simulación correcta traza rayos contra la malla real.
3. **Piezas flotantes.** Hay hojas separadas del cuerpo; una "altura máxima por columna" las trata como masa sólida.
4. **Altura del LED.** Suponer 88 mm (por el tubo) daba una figura distinta; la altura efectiva es ~95,5 mm.
5. **Plano de la pared.** La caja apoya en `z = 10`, no en 0: afecta el tamaño absoluto, no la forma.
6. **Luz bajo las láminas en la simulación.** Con el plano de cálculo en z = 0 y las láminas desde z = 10, los rayos
   muy inclinados pasaban por debajo de la caja y dejaban un marco claro alrededor de la huella. La caja ahora se
   proyecta ampliada por `L/(L-10)` (`simulate.box_shadow_mask`); la coincidencia de Zoro subió de 0,983 a 0,992.
7. **Registro por IoU global.** Comparar contra una silueta con elementos agregados (el pasto del modelo de
   referencia) engaña; hay que mirar la parte alta o usar como entrada la sombra del propio modelo.

## 4. Validación del generador

Dos pruebas contra las paredes del modelo de referencia (corte a mitad de espesor, z ≥ 35 mm, celdas de 0,5 mm):

- **Entrada = sombra exacta del modelo (1 mm/px).** 99,2–99,3 % de coincidencia en las 4 paredes; diferencia
  de espesor 0,01 mm. Aísla el generador del dibujo de la silueta.
- **Entrada = silueta dibujada aparte.** 95,4 / 95,1 / 95,1 % en las paredes izquierda, derecha y superior. La
  inferior da 74,4 % porque el modelo agrega una cúpula de pasto que la silueta no incluye.

La sombra de las paredes generadas (STL exportados y vueltos a leer) coincide con la silueta de entrada con
IoU 0,992, y las mallas salen cerradas (0 aristas abiertas, 0 no-manifold).

## 5. Lámpara circular y espesor de pared

**Anillo.** Se reemplazan las 4 láminas por un tubo `R <= r <= R + t` centrado en el LED. El campo escalar es el mismo,
`f(P) = SD(Q(P))`; cada punto del tubo `(r cos θ, r sin θ, z)` aterriza en `Q = (x, y) · L / (L − z)`. Como la distancia
del LED a la pared es `R` en toda dirección, la altura necesaria es `h = L (1 − R / ρ)` sin sectores. La grilla es
cilíndrica `(θ, r, z)` (paso de arco ≈ `h` a mitad del espesor, ~15 veces menos celdas que una grilla cartesiana) y
**periódica en θ**: se añade una columna copia de la primera para que marching cubes cierre la costura, y los vértices de
la costura se sueldan **antes** de separar cuerpos (si no, una pieza que cruce θ = 0 se parte en dos y se descarta o se
cuenta como flotante).

**Espesor.** La cara interior (donde el rayo entra) queda fija y el material crece hacia afuera. Un rayo del LED queda
bloqueado según el punto en que entra por la cara interior, así que la sombra no depende del espesor mientras la altura
requerida no supere el tope. Con el tope activo, una pared gruesa puede bloquear rayos que entran por la cara superior
(pasan por encima del borde interior pero bajan hasta la cara exterior); es un caso fuera de lo normal, porque
`plan` sube el tope para evitarlo.

Verificación (silueta sintética de 7 lóbulos, `L = 95,5`, `R = 57`): radio mínimo 57,000 y máximo `57 + t` con error
< 0,02 mm para `t = 0,8 … 8`; mallas cerradas (0 aristas abiertas); IoU sombra/silueta 0,993–0,994 para `t = 1,4, 3, 8`
y 0,9965 entre la de 1,4 y la de 8 mm. Con celdas de 0,5 mm sale bien hasta 0,8 mm de espesor.

## 6. Aristas exactas, escalonado en Z y base

**Aristas.** Con `vol = min(campo, distancia a las caras de la lámina)` las caras y aristas de la lámina caen sobre nodos
de la grilla, donde el campo vale ±1e-14: marching cubes interpola entre dos valores casi nulos y de signo arbitrario y
coloca el vértice en cualquier punto de la arista de la celda. Resultado medido: chaflanes de hasta 0,35 mm (normal
(0,71; 0,71; 0) en la arista (60, 75)), y 3 000–5 000 puntos de cada esquina que el campo da por sólidos y la malla dejaba
vacíos. Además `min(...)` satura el campo cerca de las caras (el campo cambia 2–20 mm por celda en Z), lo que falseaba la
interpolación y bajaba el borde superior ~0,2 mm con celdas de 0,5 mm. Solución: el campo se deja sin recortar dentro de
una caja ampliada 2h por lado (fuera vale −1) y la caja exacta se aplica después con una booleana. Verificado: faltantes
11 667 → 3 sobre 453 000 puntos, sesgo −0,199 → −0,002 mm, y las paredes pasan de ~140 000 a ~7 500 caras.

**Escalonado.** La rugosidad del borde era la misma con celdas de 0,5 y de 0,25 mm (0,082 mm) y bajaba a 0,0245 mm con la
silueta a 3× de resolución: la causa son los píxeles de la silueta. Con h = L (1 − r/ρ), dh/dρ = L r / ρ², así que cerca del LED
1 px equivale a más de 0,5 mm de altura. `signed_distance` usa ahora, cerca del borde, la distancia sub-píxel
(G − 0,5) / |∇G| de la silueta suavizada con σ = 1,5 px (fiable solo cerca del cruce por cero: plena hasta 0,7σ y apagada a
1,5σ). Contra la forma suave a 3×: RMS 0,063 → 0,035 mm (h = 0,5) y 0,084 → 0,038 mm (h = 0,25); σ = 2,5 ya redondea la
figura y mete sesgo.

**Base.** Placa de 1 mm + poste de Ø20 con acuerdo en el pie y rosca en la punta (45 mm de alto). Internamente la cara inferior
apoya en z = `Z_BASE`, igual que las paredes, así que la unión es por caras coplanares exactas (manifold). Al exportar,
todas las piezas se bajan `Z_BASE` mm: la base queda en z = 0…45 como la de referencia y las paredes arrancan en z = 0.

## 7. Pendientes

- Prueba de impresión y medición de la sombra real (afina `L`).
- Política automática para las piezas flotantes pequeñas (unir, podar o avisar).
- Modelar la penumbra de un LED no puntual.
- Lámpara elíptica (el modelo de OpenSCAD que inspiró el anillo la permite) y tapa/base con imanes: no incluidas.
