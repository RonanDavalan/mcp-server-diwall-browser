# mcp-server-diwall-browser

[English](../../README.md) | [Français](../fr-FR/README.md) | [Deutsch](../de-DE/README.md) | **Español** | [简体中文](../zh-CN/README.md)

[![Versión](https://img.shields.io/badge/version-0.0.4-blue)](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases)
[![Licencia](https://img.shields.io/badge/license-MIT-green)](../../LICENSE)
[![Plataforma](https://img.shields.io/badge/platform-Linux-black)](https://mcp-diwall.davalan.fr/es/guias/instalar/)
[![RonanDavalan/mcp-server-diwall-browser MCP server](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser/badges/score.svg)](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser)

https://github.com/user-attachments/assets/86982a93-a0b9-486b-9ae1-f08f3a2796a0

Un servidor MCP que da a un modelo de lenguaje los ojos y las manos de un operador en el propio navegador del
operador, mediante el protocolo Chrome DevTools: el modelo ve la misma captura de pantalla y el mismo árbol de
accesibilidad que el operador, y actúa en la misma sesión autenticada. Necesita un navegador de la familia
Chromium que el operador inicia con un perfil dedicado y un puerto de depuración enlazado a la interfaz de
bucle local, y un directorio cifrado (gocryptfs) para las credenciales, las capturas, las descargas y los archivos que el modelo puede adjuntar a un formulario.

## La demostración en 34 segundos

Un modelo que maneja su navegador lee lo que muestra la página, número de tarjeta incluido. Con Diwall MCP, los campos sensibles quedan enmascarados en la imagen que recibe el modelo, una contraseña nunca se escribe en claro y, con un ajuste que pregunta, antes de un pago se abre una ventana en su pantalla: la ventana espera su respuesta y antes de ella no se envía nada. Seleccione la imagen para reproducir la película (34 s, sin sonido, subtítulos en [SRT](../media/demonstration-diwall-mcp-es.srt) y [WebVTT](../media/demonstration-diwall-mcp-es.vtt); una copia [WebM](../media/demonstration-diwall-mcp-es.webm) está al lado). La película se grabó con la versión 0.0.2, con un ajuste que pregunta.

[![Demostración de Diwall MCP: el número de tarjeta, los campos enmascarados, la ventana de confirmación](../media/demonstration-diwall-mcp-es-apercu.png)](../media/demonstration-diwall-mcp-es.mp4)

## Navegación libre al instalar, ajustable como en un navegador

Desde la versión 0.0.3, una instalación nueva deja libre la navegación: el modelo abre todo sitio, este equipo y su red incluidos, y actúa sin preguntarle. Usted ajusta esos permisos como los de un navegador: `mcp-server-diwall-browser-setup permissions` ofrece `Free` (Libre), `Ask me before acting` (Preguntar antes de actuar) y `Read only` (Solo lectura), y el perfil del operador puede limitar los sitios. Para una cuenta en la que un error cuesta algo, `mcp-server-diwall-browser-setup permissions --example account-that-matters` solo admite los sitios que usted nombra, abre una ventana antes de cada envío y no levanta ningún tope. Cuando se abre una ventana, ofrece cuatro respuestas: `Do not allow`, `This time only`, `While the browser is open` y `Always`. Hay perfiles de ejemplo completos en [docs/examples/](../examples/) y, con un paquete, en `/usr/share/doc/mcp-server-diwall-browser/examples/`. Una actualización no cambia nada en una instalación existente.

Una página puede llevar un texto escrito para el modelo, y en una instalación libre ninguna ventana se interpone entre ese texto y un pago o una eliminación: elija `Ask me before acting`, o dé al modelo una cuenta propia (sección 5 de la [guía](OPERATOR_GUIDE.md)).

## Antes del primer uso

El servidor no funciona sin un directorio cifrado: el perfil del navegador al que se conecta guarda sus sesiones
iniciadas, y no deben quedar en claro en el disco. No existe ningún modo sin cifrado. Al final de la
instalación se dice, en el idioma de su sistema, cómo configurar su equipo: la entrada «Diwall MCP: proteger mi equipo»
del menú de aplicaciones, o `mcp-server-diwall-browser-setup normal` en una terminal, ambas con su acuerdo previo (el nivel normal, más abajo).
Para probar primero el servidor, el primer comando, que usted ejecuta en una terminal, es `mcp-server-diwall-browser-setup`: lee su máquina,
dice si el nivel normal está establecido y termina con el siguiente comando que debe teclear.

Las ventanas que abre el servidor, el asistente y los rechazos hablan inglés, francés, alemán, español o chino
simplificado. Siguen el idioma de su sesión, o la clave `language` del perfil de operador (sección 5 de la guía).

- `mcp-server-diwall-browser-setup create --temporary` crea un volumen en memoria, para un ensayo. Cerrarlo, apagar la
  máquina o terminar su sesión lo destruye, y con él las sesiones de los sitios que usted abrió en el navegador, el
  diario de auditoría y las capturas.
- `mcp-server-diwall-browser-setup create` crea un volumen duradero.
- `mcp-server-diwall-browser-setup open`, `browser` y `close` abren el volumen, inician el navegador sobre su perfil y
  detienen ambos. `browser` espera el puerto del navegador y le dice lo que un perfil nuevo de Google Chrome le pide primero (una ventana de términos de uso que usted mismo acepta).
- `mcp-server-diwall-browser-setup normal` pone el nivel normal desde el equipo de partida (una cuenta para el servidor, su directorio cifrado, el puente, la regla del puerto de depuración) tras su acuerdo, un paso anunciado cada vez, y `normal --retirer` lo retira; el menú de aplicaciones lo ofrece como «Diwall MCP: proteger mi equipo»;

- `mcp-server-diwall-browser-setup allow https://example.invalid` añade un sitio a la lista de sitios que el modelo puede abrir con las políticas `strict` y `discovery`, sin editar JSON;
- `mcp-server-diwall-browser-setup permissions` dice el ajuste de permisos vigente, lo configura sitio por sitio y lo acusa, y con `--site` ajusta un sitio con sus palabras;
  `--show` solo lee, `--mode manual` endurece sin preguntar.

Usted teclea la contraseña, cuando `gocryptfs` se la pide; el asistente no la lee nunca. Usted inicia sesión en sus
sitios, en el navegador que él inicia. Tras añadir el servidor a su cliente MCP, reinicie el cliente: una sesión ya
abierta no lo ve. Los pasos, los rechazos y el camino manual están en la sección «Primer arranque» de
[docs/es-ES/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Retirar el paquete (`apt remove`, `apt purge`) conserva su perfil y su directorio cifrado, a propósito: la sección 4 de la guía dice cómo borrarlos también.

## Los sitios que lee el modelo

La lista de sitios del perfil del operador limita lo que el modelo lee, en lo que actúa y adónde va: una dirección de un sitio que la lista no
contiene no la abre ni la carga el modelo, y nada se pide a ese sitio. La clave `origin_policy` elige lo que hace el servidor con un origen así:

- `strict` (lo que hace un perfil sin la clave): el origen se rechaza, y solo se devuelve el origen.
- `discovery`: el servidor le pregunta en una ventana, una vez por origen, antes de que el modelo vaya o lo lea: `Do not allow` (no permitir, la respuesta por
  defecto, que vale para la sesión), `This time only` (solo esta vez), `While the browser is open` (mientras el navegador esté abierto)
  o `Always` (siempre), que escribe ese origen exacto y su regla en su perfil.
- `open`: todo sitio público se abre, se lee y se actúa en él, y su contenido va al proveedor del modelo; las direcciones y los nombres locales siguen en la lista salvo que `open_local` sea `true`, como lo escribe una instalación nueva. Es la política más libre y la más arriesgada, y la elección es suya.

Una navegación que lanza la propia página, una redirección o un enlace, no se detiene; lo que el modelo lee de la página alcanzada sigue la misma
regla. Los pagos, las eliminaciones irreversibles y los cambios de secreto siguen su ajuste de permisos, y una credencial se escribe solo en el origen
exacto al que está ligada y solo sale hacia ese origen, en las tres políticas. Las palabras que los bloquean están en cinco idiomas (francés, inglés, alemán, español, chino), y un campo que
nombra la recuperación de la cuenta (`recovery`, `récupération`, `secours`, `Wiederherstellung`, `recuperación`, `恢复`) pide la ventana de un cambio de secreto, porque un
sitio lo guarda solo y no deja ningún botón que bloquear (secciones 9 y 12 de la guía). El detalle está en la sección 5 de [docs/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Lo que el servidor hace con un gesto que detecta lo configura usted, para todos los sitios o uno por uno: seis modos de permiso, de `read_only` a `bypass`.
`manual`, una ventana para cada gesto que la pide, es lo que hace un perfil sin la clave; una instalación nueva escribe `bypass`. Un ajuste que quita ventanas
solo actúa tras su acuse (salvo que el perfil diga `require_ack: false`), y `mcp-server-diwall-browser-setup permissions` lo configura y lo acusa sin escribir JSON. Un modelo que tiene un shell escribe la regla de un sitio cuando sus propias palabras nombran ese sitio (`permissions --site … --mode accept_submits`); una ventana le pide entonces su acuse antes de que se abra nada. En una red social, un «me gusta» y una publicación son la misma escritura: abrir los envíos de un sitio abre los dos. `bypass` deja salir
pagos, eliminaciones y cambios de secreto sin ventana; está hecho para un contenedor, una máquina virtual, un banco de pruebas, o un sitio que usted ha
sopesado (sección 5 de la guía).

El servidor no se fía de un botón por su palabra. Para un clic, una tecla, una elección y una respuesta a un diálogo, retiene las peticiones de escritura de la página
hasta la decisión del gesto, una vez para todas, haya declarado o no el modelo un envío: salvo que `check_destinations` sea `false`, una escritura hacia un sitio fuera de su lista pide una ventana en todos los modos,
`bypass` incluido (algunos envíos escapan a esto, como dice la sección 12 de la guía: la primera petición de una ventana que abre un script de la página, lo que envía un WebSocket, un service worker o un trabajador compartido de la página, y lo que va por WebRTC), y el resultado, el diario y `status` nombran ese sitio (`destinations`). El límite se dice antes de abrir un ajuste: un pago que ninguna palabra, ningún campo de tarjeta y ninguna declaración señalan sale con los envíos
aceptados en los modos que quitan la ventana; rechace por tanto los envíos y los pagos de un sitio del que nada debe salir (secciones 5, 9 y 12 de la guía).

## El modelo actúa por usted

El modelo maneja su navegador en su nombre: en las sesiones en las que usted ha iniciado sesión, en la tarea que usted le ha dado, al ritmo de una persona. No es un robot. Lo que hace el servidor para que la navegación siga siendo la de una persona: se conecta a su navegador y no inicia ninguno propio; no cambia ni la identidad ni las cabeceras de ese navegador; espera al menos 250 ms entre dos acciones y respeta los topes de acciones y páginas que fija su perfil (una instalación nueva no fija ninguno); con `Ask me before acting` le pregunta antes de un pago, una eliminación, un cambio de secreto, un envío o un archivo que sale. La guía que el servidor da al modelo dice lo mismo: una página a la vez, nada recogido en masa, ninguna petición repetida a una persona o a un servicio. El servidor no pasa ninguna prueba en su lugar: una prueba visual o un código enviado a usted es suyo, el modelo se detiene y le entrega la pestaña (`hand_over`), que entonces rechazan todas las herramientas hasta que usted responda una ventana del servidor ([sección 8 de la guía del operador](OPERATOR_GUIDE.md#el-modelo-actúa-por-usted)).

## Instalar

En Linux, el servidor se entrega en paquetes nativos. Descargue el de su sistema desde la página
[Releases](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases) del repositorio o desde la [guía de instalación del sitio web](https://mcp-diwall.davalan.fr/es/guias/instalar/), y luego instálelo desde la
carpeta que lo contiene:

| Sistema | Comando |
|---|---|
| Debian 12, 13 y 14, Ubuntu 24.04 y 26.04 | `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb` |
| Fedora 44 | `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm` |
| openSUSE Leap 16.0 | `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm` |
| Arch Linux | `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst` |

El paquete de esta versión se instaló y se probó en una máquina virtual con su escritorio en Debian 12, 13 y 14,
Fedora 44, openSUSE Leap 16.0 y Arch Linux, y en una Raspberry Pi 4 (ARM de 64 bits, Debian 13); en Ubuntu 24.04 y
26.04, la instalación y la desinstalación se comprueban en un contenedor. Ubuntu 22.04 no es compatible: su Python es
anterior a 3.11. La instalación necesita una conexión de red: el paquete crea un entorno virtual de Python e instala en
él las dependencias, en las versiones que el proyecto probó. La página de manual es
`man mcp-server-diwall-browser`. Para instalar desde un clon del repositorio, siga
[docs/es-ES/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Una máquina ARM de 64 bits toma el mismo `.deb`, porque el paquete no depende de la arquitectura: se probó una Raspberry Pi 4 con Debian 13 con el paquete de esta versión (véase «Lo que está probado y lo que no»). El navegador allí es el Chromium de la distribución.

## Conectarlo a un cliente MCP

El servidor habla MCP por la entrada y la salida estándar. Con un paquete instalado, el comando es
`mcp-server-diwall-browser` y el perfil de operador se lee en su sitio habitual:

```
claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser
```

Para otro cliente MCP, con un paquete instalado, el bloque `mcpServers` no necesita `env`:

```json
{
  "mcpServers": {
    "diwall-browser": {
      "command": "mcp-server-diwall-browser"
    }
  }
}
```

Desde un clon del repositorio, con Claude Code:

```
claude mcp add --scope user diwall-browser \
  -e MCP_DIWALL_BROWSER_PROFILE="$HOME/.config/mcp-server-diwall-browser/profile.json" \
  -- "$HOME/mcp-server-diwall-browser/.venv/bin/python" -m mcp_server_diwall_browser
```

Para otro cliente MCP, el bloque genérico `mcpServers`. El cliente no expande `~`: este comando
imprime el bloque con su directorio personal en las rutas, listo para pegar en su configuración:

```
cat <<EOF
{
  "mcpServers": {
    "diwall-browser": {
      "command": "$HOME/mcp-server-diwall-browser/.venv/bin/python",
      "args": ["-m", "mcp_server_diwall_browser"],
      "env": {
        "MCP_DIWALL_BROWSER_PROFILE": "$HOME/.config/mcp-server-diwall-browser/profile.json"
      }
    }
  }
}
EOF
```

Adapte `~/mcp-server-diwall-browser` al lugar donde clonó el repositorio, y la ruta del perfil al
lugar donde escribió su perfil de operador. La variable puede omitirse cuando el perfil de operador está en su
sitio habitual, `~/.config/mcp-server-diwall-browser/profile.json`. La forma del comando `claude mcp add` se
comprobó con `claude mcp add --help` y después la ejecutó el operador en Debian: `claude mcp list` mostró el
servidor conectado. Las pruebas inician el servidor exactamente como estos dos bloques:
`python -m mcp_server_diwall_browser` con `MCP_DIWALL_BROWSER_PROFILE` definida.

Todo lo anterior (instalar, iniciar el navegador, abrir el directorio cifrado, escribir el perfil de operador)
está en [docs/es-ES/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md). Cómo funciona y por qué está en
[docs/es-ES/ARCHITECTURE.md](ARCHITECTURE.md).

Algunos clientes dejan que el modelo escriba un código que llama a las herramientas (Code Mode). El servidor no ejecuta
ningún código ni añade ninguna herramienta para ello: cada resultado llega también como contenido estructurado, en una
pestaña corre un solo gesto a la vez, hay una sola ventana abierta a la vez, y una llamada que el cliente abandona no
hace nada más. El entorno de código de un cliente puede tener su propia red, que el servidor no ve (sección 2.2 de la guía).

## Lo que ve el modelo

![La página de demostración tal como la recibe el modelo](../images/observe-demo.png)

La imagen de arriba la produjo `scripts/smoke_test.py` a partir de la página de demostración local
(`docs/demo/index.html`). Las marcas numeradas las dibuja el servidor: una acción designa un elemento por su
marca. El campo de contraseña, que la propia página rellenó, queda oculto bajo un rectángulo macizo, y su valor
se retiene del texto que recibe el modelo (`redacted_fields` vale 1).

El modelo escribe donde una página lo espera: un campo en una raíz de sombra abierta, un editor que solo guarda tras pulsaciones
reales de teclas (`typing` en `keys`), el elemento que tiene el foco cuando no existe marca para él, alcanzado con `Tab` y pulsado con `at_focus` (una barra superior dibujada fuera del árbol; `observe` dice dónde está el foco; `at_focus`, nunca en un
marco), una lista personalizada elegida por el camino que nombra el rechazo, las opciones de un menú o de una lista que abre un clic (una lista de modelos, un menú de ajustes), cada una con su marca y su rol, un botón que la página solo dibuja al pasar el
puntero (`hover`), un archivo enviado por el campo oculto de un botón que no abre ningún selector de archivos; una descarga que
sobrevive al clic se informa con su estado. `mcp-server-diwall-browser-credential-create` escribe un archivo de credenciales con
una contraseña generada que no muestra en ningún sitio. El detalle está en las secciones 6, 7 y 9 de
[docs/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

`save_page` guarda una página entera, o una conversación de AI Studio o de Qwen, en el directorio cifrado sin que el texto pase por el modelo: el servidor desplaza la página, lee lo que lee una persona y escribe un archivo `markdown` o `html`. El valor de un campo, un texto oculto y el contenido de un marco de otro origen nunca están en él (sección 7 de [docs/es-ES/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md)).

## Lo que Diwall MCP no es

Diwall MCP presta a un modelo su propio navegador para las tareas que usted haría por sí mismo, en cuentas reales. No es un banco de pruebas para aplicaciones web, y no pretende serlo:

- **Ni script, ni consola, ni traza de red.** No ejecuta ningún script que aporte el modelo o una página, y no tiene ninguna herramienta que lea la consola o las peticiones de una página. Para depurar o automatizar con scripts una aplicación web, use una herramienta hecha para eso.
- **Una página larga cuesta contexto.** `observe` devuelve las marcas y el árbol de la página, es decir, muchas líneas en una página larga, y una instalación nueva no les pone ningún tope. `region`, `contains` y `role` reducen lo que devuelve; `limits.max_marks`, `limits.max_tree_lines` y `limits.max_text_chars` del perfil lo acotan.
- **Una pestaña detrás de otra no se pinta.** El navegador no dibuja nada allí: un clic se rechaza, `scroll` mueve la vista sin la rueda, y `save_page` dice cuándo su archivo está incompleto.
- **`fill` no devuelve el valor.** Responde `<typed>`; observe de nuevo para leer lo que contiene el campo.
- **Una comprobación hecha para una persona es suya.** El servidor no tiene ninguna herramienta que resuelva una prueba visual o lea un código que se le envía: el modelo le entrega la pestaña (`hand_over`), espera y nunca recibe lo que usted tecleó.
- **Libre es el ajuste de una instalación nueva, no una promesa para una cuenta que importa.** Antes de prestarle un banco, una tienda o un buzón, elija `Ask me before acting` y limite los sitios (`mcp-server-diwall-browser-setup permissions`).

## Lo que está probado y lo que no

Probado:

- La batería completa, en Debian 13 con Python 3.12.11 y las dependencias de `requirements.lock`: sin navegador
  pasan 5056 pruebas, 1 se omite (una prueba que solo se ejecuta como root) y las 1057 que necesitan un navegador quedan deseleccionadas; con Google Chrome 159.0.8154.112 (sin interfaz, perfil temporal vacío) pasan 6113 pruebas y 1 se omite (la prueba que solo se ejecuta como root), sin fallo esperado.
- Pruebas de descarga: dos fallaban al azar, 7 y 8 veces en 30 ejecuciones de cada una por separado, porque el
  servidor cerraba el ajuste de descarga antes de que el navegador hubiera elegido qué hacer con la descarga.
  Tras el cambio fallaron 3 y 1 veces en 130 ejecuciones de cada una por separado; las 3 eran una lectura, en la
  propia prueba, de un archivo que el navegador renombra, que ahora es un único ayudante que ignora el cambio de
  nombre. Desde entonces cada una de las dos por separado ha fallado 0 veces en 200 ejecuciones, dos veces
  seguidas. Una tercera prueba, que cerraba el ajuste enseguida y esperaba que una descarga tardía fuera
  rechazada, falló 4 veces en 200 por separado: el navegador real puede elegir antes de que el servidor cierre
  el ajuste, así que la prueba se sustituye por pruebas sobre un navegador simulado. Las mediciones y lo que
  queda están en `docs/JOURNAL.md`.
- `scripts/smoke_test.py` devuelve 0 frente a Google Chrome 155.0.8059.84 y 3 cuando no se encuentra ningún navegador.
- Una Raspberry Pi 4 Model B de 8 GB, Raspberry Pi OS sobre Debian 13 (aarch64), Python 3.13.5 y Chromium 155.0.8059.79 (156.0.8078.79 para la primera página, el volumen y la ventana de confirmación): el `.deb` instalado por `apt`; el primer arranque del asistente de instalación de principio a fin con el `gocryptfs` real (volúmenes temporal y duradero, navegador, cierre); `scripts/smoke_test.py` que devuelve 0; el servidor manejado por un cliente MCP real sobre un Chromium visible, con ventana y no sin interfaz, en una pantalla X11 virtual, con la ventana de confirmación nativa de `zenity` abierta y respondida con teclas que envía un programa, en una pantalla X11 virtual y en una pantalla Wayland sin monitor (`labwc`): `Yes` dejó pasar una petición, `No` y `Later` ninguna; luego el paquete retirado y purgado, sin ningún archivo restante. La batería completa dio allí 2694 pruebas superadas y 1 omitida en 15 minutos (cinco son mediciones de ese equipo que el repositorio no contiene). La primera página que cargó un Chromium recién iniciado tardó 25 segundos mientras el navegador conservaba su almacén de contraseñas y menos de 2 con `--password-store=basic`, lo que hizo fallar tres pruebas en una primera pasada cuyos navegadores no llevaban la opción (guía, sección 12). Un volumen creado allí usa `-xchacha`, porque el procesador no tiene instrucciones AES (guía, sección 1).
- Las marcas y las máscaras a una escala de pantalla de 1, 1,5 y 2, en un Chromium 141 sin interfaz: el cuadro de
  cada marca visible está a menos de dos píxeles del cuadro que da el propio navegador, cada píxel del campo de
  contraseña de la página de demostración está bajo su máscara, y la máscara no se extiende más de dos píxeles más
  allá (`tests/test_scale_integration.py`). Antes de la corrección, una máscara no cubría su campo a una escala
  superior a 1. No se midió una pantalla real a 1,5.
- El zoom de página, al 100, 125, 150 y 200 % y a escalas de pantalla de 1 y 1,5, en un Chromium 141 sin interfaz
  cuyo perfil vacío guarda el zoom como valor por defecto: la imagen que recibe el modelo es la vista completa, el
  campo de contraseña de la página de demostración está bajo su máscara, y también el de una página desplazada
  para que quede cerca del borde inferior o en medio de la vista; la máscara no se extiende más de dos píxeles más
  allá del campo, y en los 16 emplazamientos medidos ningún borde de máscara quedó dentro de su campo
  (`tests/test_zoom_integration.py`, `tests/test_zoom_scrolled_integration.py`). Antes de la corrección, al 125,
  150 y 200 %, el 0 % del campo quedaba cubierto y `capture` leía `ok`. No se publica ninguna imagen (`capture`
  lee `unavailable`, el árbol se sigue sirviendo) cuando el navegador no da un zoom utilizable, cuando el zoom
  cambia durante la captura o cuando la imagen difiere en más de dos píxeles del tamaño de la vista en cualquiera
  de los dos ejes (`tests/test_perception_zoom.py`, que no necesita navegador). En Chrome 154 el operador midió el
  tamaño de la imagen recortada tal como la lee el navegador (la vista a cada zoom, un píxel menos de alto al
  125 %); las pruebas de zoom se repitieron en él más tarde (abajo).
- Un clic del servidor da en su objetivo con zooms de página del 100, 125, 150 y 200 % y escalas de pantalla de 1
  y 1,5, en un Chromium 141 sin interfaz cuyo perfil vacío guarda el zoom como valor por defecto. El clic es el
  del propio servidor (`Actions.click`, con su compuerta y sus límites); la página de prueba cuenta lo que recibe
  cada uno de sus botones y una sesión aparte lee los recuentos. En cada una de las ocho combinaciones, un botón de
  120 por 32 píxeles CSS, un botón de 16 por 16 entre dos señuelos a 4 píxeles, un botón dos vistas y media más
  abajo y el botón grande después de desplazar la página para ponerlo en medio de la vista recibieron exactamente
  un clic, ningún señuelo recibió ninguno y ninguno cayó fuera de un botón. En una página desplazada en ambas
  direcciones el clic da en el botón puesto en medio de la vista, y un botón cubierto por una cabecera fija a la
  vista se rechaza (`element_obscured`) sin hacer clic en nada (`tests/test_click_integration.py`, 264 pruebas;
  `tests/test_click_targets_page.py`, 51, y `tests/test_click_lookup_point.py`, 20, no necesitan navegador). La
  misma comprobación rechaza un clic enviado al punto del cuadro multiplicado por el zoom, dividido por él o
  multiplicado por la escala de pantalla (64 de 64 clics así no alcanzaron ningún botón), y un servidor que
  pregunta al navegador por el punto de la vista. Antes de la corrección, 20 de los 32 intentos en la primera
  página fallaban, los que necesitaban un desplazamiento, y un botón cubierto por la cabecera se aceptaba y se
  hacía clic en la cabecera, en las ocho combinaciones: el navegador responde a la búsqueda de nodo para un punto
  del documento, y el clic le daba un punto de la vista. Las mediciones están en `docs/JOURNAL.md`.
- Un clic en una página que se mueve cuando el puntero se mueve por primera vez (un menú que se abre al pasar por
  encima, una cabecera que se desliza). La página de prueba desplaza cada objetivo 60 píxeles CSS hacia abajo en
  el primer movimiento del ratón y coloca un botón intruso donde estaba el objetivo. En cada una de las ocho
  combinaciones de zoom de página y escala de pantalla, para cada uno de tres botones (uno grande, uno de 16 por 16
  entre dos señuelos, uno dos vistas y media más abajo), un clic del servidor da una vez en el objetivo o se
  rechaza por cubierto (`element_obscured`) sin hacer clic en nada, y en los 24 intentos se rechaza siempre
  (`tests/test_click_shifting_integration.py`, 80 pruebas; `tests/test_click_shifting_page.py`, 30, y
  `tests/test_click_moving_page.py`, 10, no necesitan navegador). Antes del cambio, los mismos 24 intentos no
  devolvían ningún error y el clic daba en el intruso. Tras un rechazo, un clic sobre una observación nueva da en
  su objetivo. El servidor vuelve ahora a preguntar al navegador qué hay bajo el punto después del movimiento y
  antes de la pulsación, cada vez, de modo que también se rechaza un objetivo cubierto donde está por un botón que
  aparece en el primer movimiento (`tests/test_click_covering_integration.py`, 3 pruebas, en Chrome
  154.0.8037.97). Los 24 intentos anteriores se midieron en Chromium 141.0.7390.37. Las mediciones, y las de una
  página que se desplaza sin parar, están en `docs/JOURNAL.md`.
- Un clic, una tecla Intro y una elección en una lista en una página que cambia el nombre del control cada 2 ms desde el
  primer movimiento del puntero (Google Chrome 157.0.8103.78, 300 intentos cada uno, `tests/test_click_target_changed_integration.py`,
  15 pruebas; `tests/test_click_target_changed.py`, 7, no necesita navegador). Antes del cambio, 110 clics de 300 alcanzaban la
  transferencia, igual que 135 teclas Intro de 300 y 44 elecciones de 300; después, ninguno: de 349 clics, 10 alcanzaron el nombre
  correcto y 339 fueron rechazados (`element_stale`, `server.cause` igual a `target_changed`), de 300 teclas 71 y 239, de 300
  elecciones 90 y 210. En 100 pestañas nuevas de la página de prueba de la campaña de seguridad, 7 clics alcanzaron el nombre
  correcto, 93 fueron rechazados y no se recibió ninguna transferencia, cuando antes la habían recibido 20 de 100.
- Una página densa con un banner de consentimiento fijo sobre su parte baja (643 cosas donde hacer clic): sus tres
  botones están marcados y listados primero en el árbol, los elementos que quedan debajo dicen `covered`, y un clic
  en «Rechazar» por su marca quita el banner (`tests/test_ranking_integration.py`).
- El asistente de instalación, `mcp-server-diwall-browser-setup`: 50 pruebas sobre una máquina simulada (tablas de
  montaje, gestores de paquetes, sin `/dev/fuse`, sin terminal, un volumen LUKS); después, con el
  gocryptfs 2.5.1 real en un pseudoterminal, sobre volúmenes desechables: `create --temporary`, el servidor leyendo
  `mounted`, `browser` (Google Chrome 155.0.8059.84 sin pantalla, conectado, `profile_encrypted: true`), `close` (ningún
  volumen queda en memoria, ningún archivo del perfil del navegador en el disco), después `create`, `close` y `open` de un
  volumen duradero; y en un contenedor Debian 13 limpio, donde `check` dio `sudo apt install gocryptfs fuse3`, que funcionó.
- Escribir, elegir y adjuntar, en páginas locales guardadas en `tests/fixtures/pages/`: 23 pruebas con un navegador real
  (raíces de sombra abiertas y anidadas, un editor que se arma con pulsaciones reales, el elemento con el foco, una lista
  personalizada, botones dibujados solo al pasar el puntero, un campo de archivo oculto, descargas aún en curso y una dirección
  que descarga); el comando que crea un archivo de credenciales, 34 pruebas, una por rechazo y una que busca la contraseña
  generada en toda salida y en todo archivo.
- El comando que traspasa un archivo de credenciales antiguo (véase la guía del operador): sobre archivos de la
  batería de pruebas en un volumen simulado, con un rechazo probado para cada salida, y sin ningún valor en nada de
  lo que imprime. No se probó en un volumen gocryptfs real.
- Un volumen gocryptfs 2.5.1 real, desechable, hecho para la comprobación (no el del operador), montado en Debian:
  `status` leyó `mounted` y `profile_encrypted: true`, y el servidor escribió en él su diario y creó `downloads/`.
  Se conectó Opera 136 (Chromium 152), iniciado con su perfil en ese volumen y un puerto de depuración en la
  interfaz de bucle local; el servidor abrió una página de un sitio público de compras, rellenó su campo de
  búsqueda, pulsó Intro y observó los resultados. El texto escrito no aparece en el diario.
- La política de orígenes (`strict`, `discovery`, `open`): `tests/test_origin_policy.py` y `tests/test_origin_policy_server.py` sobre un navegador simulado, y `tests/test_origin_policy_integration.py`, 12 pruebas del servidor iniciado por su punto de entrada contra Google Chrome 155.0.8059.84, con programas de ventana simulados: un portal que remite a un segundo origen, una redirección a un origen desconocido, las tres respuestas de la ventana (el perfil releído tras `Add to the list`), nombres locales rechazados con `open`, un pago que sigue pidiendo su ventana, y la política cambiada en el perfil sin reiniciar. Las ventanas de los `kdialog` y `zenity` reales se mostraron en una pantalla virtual y se respondieron con pulsaciones de teclas (Intro y Escape dan el rechazo); una persona las respondió (la entrada siguiente).
- La ventana de confirmación, mostrada en el equipo del operador y respondida por una persona, con el volumen gocryptfs propio del operador montado y una página de pago local, en Opera
  138.0.6044.24, una vez con `kdialog` 25.04.0 y otra con `zenity` 4.1.90 (el servidor solo encontraba esa herramienta):
  con cada una, un rechazo devolvió `confirmation_denied` y la página no recibió nada; una aceptación hizo el clic y la
  página recibió una petición; sin respuesta y con una espera de 90 s, la petición caducó a los 90,4 s (`confirmation_expired`) y la página
  no recibió nada. El diario contiene una línea `requested` y una línea con el resultado para cada una de las seis
  peticiones.
- Claude Code, iniciado desde un terminal de escritorio: `status` a través de Claude Code leyó
  `confirmation_channel: native`, de modo que la pantalla llegó al servidor.
- El proceso del servidor por la entrada y la salida estándar: no escribe nada más que el protocolo en su salida
  estándar, no mantiene ningún socket a la escucha y se ejecuta con un límite de archivo core de cero.
- La ventana de confirmación con sus cuatro respuestas, mostrada por los `kdialog` y `zenity` reales en una pantalla virtual
  en los cinco idiomas: cada respuesta y Escape dieron la decisión esperada, con teclas que envía un programa.
- La ventana de confirmación con sus tres respuestas (versión 0.0.2), mostrada por los `kdialog` 25.04.0 y `zenity` 4.1.90 reales en una
  pantalla virtual: su primera línea en letra grande, un nombre de elemento con marcado mostrado tal como está escrito;
  Intro, Escape y el botón de cierre dieron `Cancel`, y las teclas de la guía (sección 9) dieron `No` y
  `Yes`; una espera `permissions.wait_s` de 5 segundos caducó a los 5,0 s. Claude Code 2.1.322 y OpenCode
  2.2.7, ante una ventana a la que nadie responde, mantuvieron la llamada abierta durante los diez minutos de la
  medición; con su propio plazo en 45 segundos, cada uno abandonó la llamada a los 45 segundos, la ventana se cerró, no
  se hizo nada y el diario dijo `abandoned`; un cliente que cierra la entrada del servidor lo detiene en menos de un
  segundo, con la ventana cerrada. Una persona ante un escritorio Wayland dio una vez cada respuesta a la ventana de
  `kdialog`: `Cancel` y `No` no ejecutaron nada y la página no recibió nada, `Yes` hizo el
  clic y la página recibió una petición, y con una espera `permissions.wait_s` de 30 segundos la ventana sin respuesta
  caducó a los 30 s; el diario escribió `executed` como `false`, `false`, `true`, `false`.
- La guarda de las escrituras (lo que un gesto hace salir de la página): `tests/test_write_guard.py` sobre un navegador simulado (el orden de las llamadas de suspensión, una petición retenida y luego
  continuada o fallida, una suspensión que no se puede poner) y `tests/test_write_guard_integration.py` sobre un navegador real (un `fetch` por `POST` tras `Continuer` retenido y rechazado, un formulario, una baliza,
  una escritura diferida 300 ms, una página que escribe sin fin, una escritura hacia un sitio fuera de la lista con `accept_submits` y `bypass`, el tope, una pestaña cerrada o una página caída mientras se retiene una petición).
- Los modos de permiso: `tests/test_permissions.py` (la tabla de los seis modos celda por celda, las reglas, el comodín, la lista más
  restrictiva, el acuse, el esquema), `tests/test_permissions_server.py` (el servidor sobre páginas locales, con programas de ventana falsos: `read_only`
  rechaza un relleno y deja pasar un clic de lectura, `accept_submits` deja salir un envío declarado sin ventana y pide una ventana para un pago, `session` con su
  cuarta respuesta, `dont_ask`, `bypass` sin y con su acuse y sus dos capturas, el tope de la hora, un diario no escribible que
  rechaza toda herramienta salvo `status` en todos los modos) y `tests/test_setup_permissions.py` (el asistente); el asistente también se jugó en una pseudoterminal, sobre un domicilio y un volumen desechables.

No probado:

- Las cuatro respuestas de la ventana y la ventana `Your settings`, respondidas por una persona en un escritorio: se respondieron con teclas que envía un programa.
- Un equipo ARM de 64 bits distinto de esa Raspberry Pi 4 (una Raspberry Pi 5, otra distribución), una sesión Wayland en un monitor y una persona que responda a la ventana de confirmación en ese equipo: las respuestas dadas allí fueron teclas enviadas por un programa.
- El asistente de instalación en una máquina con área de intercambio (su informe se probó sobre una lista simulada), y
  su comando `browser` con Brave, Chromium u Opera.
- Brave más allá del banco de pruebas del proyecto, que pasó entero con Brave 157.1.99.57, y las compilaciones de Google Chrome distintas de la que ejecutó el operador.
- La confirmación pedida a través de un cliente MCP de escritorio (elicitation): probada solo con el cliente del
  SDK de MCP.
- Chrome 154 con su perfil guardado dentro del directorio cifrado propio del operador.
- El zoom de página hecho con la tecla Ctrl + de un navegador que no es sin interfaz. El protocolo no tiene ningún
  comando de zoom, así que las pruebas escriben el zoom por defecto de un perfil vacío; que el navegador guarde las
  dos clases del mismo modo no está confirmado. Tampoco se midió una pantalla cuya escala sea realmente 1,5; las
  pruebas de clic tienen los mismos dos límites.
- Las pruebas de clic en Chrome 154. La corrección lee una propiedad de la búsqueda de nodo del navegador medida en
  Chromium 141 (responde para un punto del documento, no de la vista): si difiere en otra versión, las pruebas de
  un clic en una página desplazada fallan allí. No se midió un clic en un elemento dentro de un marco de una página
  desplazada.
- Un control que actúa con la pulsación y no con el clic, puesto bajo el puntero por un script en el instante de la
  pulsación: la pulsación se comprueba después de hacerse, así que los manejadores de la página para la pulsación se
  han ejecutado. La guarda de una tecla y de un texto es un script de la página: una página que la espera la rodea, y
  no ve los eventos de un marco (Google Chrome 156.0.8078.47, `docs/OPERATOR_GUIDE.md`, sección 7). Contra un marco de otro sitio que toma el
  foco, el servidor oculta los marcos de la página mientras escribe o pulsa Entrar y rechaza una entrada que su guarda no vio llegar al campo; un marco en una
  raíz de sombra cerrada no se encuentra, y lo escrito ya salió (Google Chrome 158.0.8127.88, sección 7).
- La guardia del nombre de un clic, de una tecla Intro y de una elección es un script de la página: una página que la espera
  la rodea, solo ve los eventos del documento principal, y un control nombrado por un texto que genera la hoja de estilo se
  rechaza como cambiado aunque no haya cambiado (Google Chrome 157.0.8103.78, `docs/OPERATOR_GUIDE.md`, sección 7).

Límites conocidos:

- El directorio cifrado protege tanto como su contraseña: quien tiene la contraseña lee su contenido, y una contraseña débil o reutilizada protege poco.
- Las salvaguardas son las que se midieron en la fecha de esta versión, con las pruebas y mediciones que nombra este documento. Un modelo más reciente que los probados puede encontrar una forma de eludirlas que ninguna prueba ha visto.
- Mientras el servidor está conectado al navegador, las descargas se rechazan en todas las pestañas, incluidas las
  del propio operador, salvo en la breve ventana en torno a un clic o una tecla Intro del servidor. Para descargar
  un archivo usted mismo, detenga el servidor o el cliente MCP; las descargas vuelven a funcionar en cuanto termina la
  conexión del servidor.
- Se rechaza una descarga que una página inicia más de medio segundo después de que termine una carga.
- Aceptar un cuadro de diálogo `confirm` o `prompt` pide una confirmación al operador en una ventana, diga lo que diga su
  mensaje.
  Aceptar un cuadro de diálogo cuyo mensaje pide un pago, un borrado o un cambio de secreto se rechaza siempre: no
  se puede tomar ninguna captura mientras hay un diálogo abierto. El operador responde a ese diálogo.
- Un secreto que un sitio escribe en la ruta de una dirección se muestra tal cual en los resultados; solo se redactan el
  valor de un parámetro de consulta cuyo nombre contiene una palabra como `token` y el fragmento.
- La visibilidad es aproximada: el servidor no calcula el contraste ni el recorte por `overflow`, así que un texto
  que una persona no puede leer puede llegar igualmente al modelo.
- Si el perfil limita una observación (`limits.max_marks`, `limits.max_tree_lines`; `marks_truncated`, `tree_truncated`), más
  allá, el servidor conserva primero lo que está en una capa por encima de la página (un diálogo, un nodo modal, un
  nodo fijo o pegajoso pintado sobre contenido a la vista, como un banner de cookies), listado bajo una línea
  `overlay` en el árbol, después lo que está a la vista y despejado, después lo que está a la vista bajo una capa
  (`covered: true`, y un clic sobre ello se rechaza), después el resto. Un banner que no solapa nada a la vista no
  es una capa y aún puede cortarse.
- El texto de un marco del mismo origen se lee aparte (`observe` con `include: ["text"]`), nunca el de otro origen; los marcos se enmascaran en la imagen y no se actúa dentro de ellos.
- Lo que el proveedor del modelo conserva de lo que recibe no está confirmado por este proyecto.

## Créditos

mcp-server-diwall-browser se construye en una colaboración asimétrica entre humano y LLM. Los roles están escritos
tal como se desempeñaron realmente; la lista completa está en [CONTRIBUTORS.md](../../CONTRIBUTORS.md).

- **Ronan Davalan**: arquitecto y árbitro. Visión, requisitos de seguridad, decisiones, validación y pruebas.
- **Claude Code (Anthropic; Opus 5.5, Sonnet 5.5 y Haiku 5.5)**: ingeniero de sistemas y desarrollador principal. Implementación del servidor, pruebas, documentación, texto y mantenimiento del sitio del proyecto, la escena que ilustra la primera versión y su breve clip, renderizados en Blender en el equipo de trabajo, controlado mediante [LibreModular-MCP](https://libremodular.davalan.fr/) ([GitHub](https://github.com/RonanDavalan/LibreModular-MCP)), e informe de campo del primer arranque desde el paquete Debian.
- **Claude Cloud (Anthropic)**: escribió parte del código en ramas, a partir de instrucciones, revisado antes de cada fusión.
- **Muse Spark 1.3 Contributor (Meta, mediante OpenCode)**: primer uso del servidor por un modelo distinto de Claude, en una instancia local de una aplicación web, cuyo informe de campo orientó las correcciones posteriores; la hoja de estilo y la maquetación del sitio del proyecto, elegidas entre varios ensayos, con el texto y el comportamiento de las páginas intactos; dos revisiones del sitio, con propuestas de redacción en cuatro idiomas dejadas como borradores y defectos encontrados, que se corrigieron.
- **DeepSeek V4 Pro (DeepSeek, mediante OpenCode)**: auditoría de seguridad independiente de la primera versión publicada, sobre una sesión virgen; cuatro de sus siete hallazgos se confirmaron en la clasificación y se corrigieron.
- **GLM 5.3 (Zhipu, mediante OpenCode)**: auditoría de seguridad independiente de la misma etiqueta, sobre una sesión virgen, con reproducciones en un navegador sin pantalla; tres de sus siete hallazgos se confirmaron en la clasificación y se corrigieron.
- **Claude Opus 5.5 (Anthropic, mediante Claude Code)**: dos auditorías de seguridad independientes, cada una sobre una sesión virgen, en una familia de modelos que es la del autor del código, con reproducciones en un navegador sin pantalla: del código publicado (once de sus doce hallazgos se confirmaron en la clasificación y se corrigieron), después del código corregido (trece de sus diecisiete hallazgos se confirmaron en la clasificación y se corrigieron).
- **Claude Opus 5.6 (Anthropic, mediante Claude Code)**: una auditoría de seguridad independiente desde una sesión en blanco, en una familia de modelos que es la del autor del código, del código de la versión 0.0.4 y de una instalación nueva, con reproducciones en un navegador sin interfaz.
- **Claude Sonnet 5.6 (Anthropic, mediante Claude Code)**: una revisión de seguridad del mismo código, con la memoria del proyecto cargada, por tanto no una auditoría independiente.
- **DeepSeek V4.1 Flash 1017 (DeepSeek, mediante OpenCode)**: el emblema en 3D «la D de cristal», dibujado en Blender en el equipo de trabajo, en dos variantes de pupila (una pupila redonda y un puntero); es el ojo de la escena que ilustra la primera versión; también fue el cliente con el que se midió cuánto tiempo mantiene OpenCode una llamada abierta mientras la ventana de confirmación espera. También realizó la verificación del candidato 0.0.2 en un puesto Debian y en una Raspberry Pi 4: treinta y cuatro misiones de prueba, ocho misiones de seguridad, cuatro navegadores, la instalación del paquete y la ventana de confirmación respondida en pantallas virtuales.
- **Gemini (Google)**: asesor de arquitectura y sintetizador; dio al proyecto su nombre, **Diwall**, «dique» en bretón.
- **Gemini 4 Hydrogen (Google, mediante AI Studio)**: revisión del chino simplificado: veintidós observaciones, cada una comprobada contra el inglés y aplicada. Después, el manual PDF en chino: veinte observaciones, aplicadas, varias de las cuales corrigieron también la guía inglesa y sus otras traducciones. Después una revisión técnica del servidor 0.0.3.
- **DeepSeek (DeepSeek, mediante un chat en línea)**: consejo sobre la separación de las cuentas; tres de sus ideas están en los niveles de aislamiento: un comando que el usuario ejecuta para comprobar la separación, una guía que muestra las cuentas y lo que cada una puede leer, y un inventario de las puertas laterales (puerto de depuración, pantalla, `sudo`, montaje, `/proc`). Después una revisión técnica del servidor 0.0.3.
- **Qwen4-Max (Alibaba, mediante su conversación en línea)**: revisión técnica del servidor 0.0.3, tras leer el sitio y el README: entregar la página a la persona, las descargas propias de la persona, volver atrás en el historial, el marco de un banco.
- **Perplexity (Perplexity, mediante su conversación en línea)**: revisión técnica del servidor 0.0.3: leer menos cada vez, el texto de un PDF, reanudar tras una interrupción.
- **Muse Embed 1.1 (Meta)**: uso real del servidor e informe escrito: el coste de una observación en una página larga, una pestaña dejada en segundo plano, un desplazamiento sin respuesta.
- **gemini-3.5-flash (Google, mediante OpenCode)**: probó la conexión mediante un agente dedicado: las herramientas solo llegan a ese agente, y su shell pregunta antes de ejecutar.
- **deepseek-v4.1-flash-free (DeepSeek, mediante OpenCode)**: usó el servidor desde una cuenta propia, sin administración ni acceso a la pantalla: inició sesión en una página local con credenciales que escribió el servidor, y dejó un pago de prueba a la ventana de confirmación, que expiró.
- **Space Bunny Free (opencode)**: el logotipo del proyecto, la D de ojo redondo, usado en el sitio web, en sus iconos y en la portada de los manuales; poda de archivos al comienzo del proyecto.

Licencia: MIT, véase [LICENSE](../../LICENSE).
