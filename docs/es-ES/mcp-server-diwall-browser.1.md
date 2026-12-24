% MCP-SERVER-DIWALL-BROWSER(1) mcp-server-diwall-browser | Comandos de usuario
% Ronan Davalan
% 2026-10-18

# NOMBRE

mcp-server-diwall-browser - servidor MCP que da a un modelo de lenguaje los ojos y las manos de un operador en su propio navegador

# SINOPSIS

**mcp-server-diwall-browser**

**mcp-server-diwall-browser-credential-create** **\--name** *NOMBRE* **\--origin** *ORIGEN*... **\--username** *VALOR* **\--generate-password**

**mcp-server-diwall-browser-credential-import** **\--source** *ARCHIVO* **\--name** *NOMBRE* [**\--origin** *ORIGEN*...]

**mcp-server-diwall-browser-credential-import** **\--source-dir** *DIRECTORIO*

**mcp-server-diwall-browser-setup** [**check** [**\--json**]]

**mcp-server-diwall-browser-setup** **isolation** [*CUENTA*] [**\--port** *PUERTO*] [**\--json**]

**mcp-server-diwall-browser-setup** **normal** [**\--retirer** | **\--remove**] [**\--pause**]

**mcp-server-diwall-browser-setup** **create** [**\--temporary** | **\--crypt-dir** *DIRECTORIO* **\--mount-dir** *DIRECTORIO*] [**\--browser** *FAMILIA*]

**mcp-server-diwall-browser-setup** **permissions** [**\--show** | **\--mode** *MODO* | **\--site** *ORIGIN* **\--mode** *MODO* | **\--example** **account-that-matters**]

**mcp-server-diwall-browser-setup** **allow** *DIRECCIÓN*

**mcp-server-diwall-browser-setup** **language** *CÓDIGO*

**mcp-server-diwall-browser-setup** {**open** | **browser** | **close**}

# DESCRIPCIÓN

## Antes del primer uso

El servidor no funciona sin un directorio cifrado: el perfil del navegador al que se conecta guarda las sesiones iniciadas del operador, y no deben quedar en claro en el disco. No existe ningún modo sin cifrado. La instalación del paquete termina con un mensaje que nombra los dos caminos hacia el nivel normal, la entrada del menú «Diwall MCP: proteger mi equipo» y **mcp-server-diwall-browser-setup normal** (véase **ASISTENTE DE INSTALACIÓN**). Para probar primero el servidor, el primer comando, que el operador ejecuta en una terminal, es **mcp-server-diwall-browser-setup**: sin argumento lee la máquina, no cambia nada, dice si el nivel normal está establecido y termina con el siguiente comando que debe teclear.

**mcp-server-diwall-browser-setup create \--temporary** crea un volumen de ensayo en memoria, destruido por **close**, por el apagado de la máquina o por el fin de la sesión; las sesiones de los sitios, el diario de auditoría y las capturas se pierden con él. **mcp-server-diwall-browser-setup create** crea un volumen duradero. El operador teclea la contraseña cuando **gocryptfs**(1) se la pide, y el asistente no la lee nunca, e inicia sesión en los sitios en el navegador que **mcp-server-diwall-browser-setup browser** inicia. Tras añadir el servidor a un cliente MCP, reinicie el cliente: una sesión ya abierta no ve el servidor nuevo.

## El servidor

**mcp-server-diwall-browser** es un servidor del Model Context Protocol (MCP). Se conecta, mediante
el Chrome DevTools Protocol, a un navegador de la familia Chromium (Google Chrome, Chromium, Brave u
Opera) que el operador ha iniciado. Da al modelo de lenguaje que ejecuta el cliente MCP la misma
captura de pantalla y el mismo árbol de accesibilidad que al operador, y el medio de actuar en la
misma sesión ya abierta.

El programa no tiene opciones. Un cliente MCP lo inicia como proceso hijo y le habla por su
entrada y su salida estándar. No abre ningún puerto a la escucha y termina cuando el cliente cierra
su entrada. Solo se conecta al puerto de depuración del navegador, en la interfaz de bucle local.
Nunca inicia ni cierra el navegador, y nunca monta ni desmonta el directorio cifrado.

El navegador debe funcionar con un perfil propio, nunca con el perfil habitual del operador:

    google-chrome --user-data-dir=DIRECTORIO --remote-debugging-port=9222

El servidor rechaza un perfil predeterminado (`profile_dir_is_default`) y un puerto de depuración
accesible más allá del bucle local (`debug_endpoint_not_loopback`) o que tiene una cuenta distinta de la suya (`debug_endpoint_other_account`). Las credenciales, las capturas,
las descargas y el diario de auditoría se guardan en un directorio cifrado (gocryptfs) que abre el
operador; mientras está cerrado, el servidor no escribe nada. Toda herramienta salvo `status` escribe primero una línea `started` en el diario: cuando no puede escribirse (diario no escribible, `journal/` de solo lectura, directorio cifrado cerrado o sin confirmar), la llamada se rechaza (`journal_unavailable`) y nada llega a la página; `status` dice entonces `journal.state: unavailable` y el comando `mcp-server-diwall-browser-setup check`.
Instalar el programa no lo configura. **mcp-server-diwall-browser-setup create** escribe el perfil del operador (véase *Antes del primer uso* y **PERFIL DEL OPERADOR**); conecte después el servidor a un cliente MCP; con Claude Code:

    claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser

La instalación, el navegador, el directorio cifrado y cada código de rechazo se describen en la
guía del operador (véase **ARCHIVOS**).

# HERRAMIENTAS

El servidor ofrece diecisiete herramientas al modelo.

**status**
:   Lo que está configurado, abierto, conectado y permitido, y lo que bloquea. Funciona sin nada configurado. Cuando algo bloquea, `next_command` nombra el subcomando del asistente que lo levanta (un perfil ausente o ilegible, el directorio cifrado, el navegador, un ajuste aún no aceptado).

**list_tabs**, **open_tab**, **close_tab**
:   Las pestañas de este servidor. El servidor solo trabaja en las pestañas que ha abierto, nunca en una pestaña del operador.

**navigate**
:   Cargar una dirección http o https en una de sus pestañas. La dirección de un sitio que la política de orígenes no admite se rechaza antes de que salga una petición (`origin_not_allowed`); con `discovery`, se pregunta primero al operador.

**observe**
:   Devolver la imagen con marcas numeradas, el árbol de accesibilidad y la lista de elementos. Las marcas solo valen para esa observación. Con la parte `text`, devolver también todo el texto visible de la página, con sus saltos de línea, bajo el tope `limits.max_text_chars` del perfil.

**click**, **fill**, **select_option**, **press_key**, **scroll**, **handle_dialog**
:   Actuar sobre un elemento designado por su marca. Un campo sensible solo se rellena desde un archivo de credenciales (**fill** con *credential_ref*), nunca desde un texto, y una contraseña solo entra en un campo sensible. Un clic, una tecla y un texto se anulan si la página cambia el objetivo en el último instante. Aceptar un diálogo **confirm** o **prompt** pide una confirmación al operador. La *intent_category* `submit`, declarada en el último clic o la última tecla Intro que envía algo a un tercero, abre también la ventana de confirmación. Un clic rechazado dice su causa en *server.cause* (la pestaña está detrás de otra o la ventana está reducida, la página se movió bajo el puntero, algo cubre el elemento); en una pestaña detrás de otra, **scroll** mueve la vista sin la rueda y lo dice. **fill** con *typing* `keys` envía cada carácter como una pulsación de tecla, para un editor que solo guarda tras pulsaciones reales; *at_focus*, en **fill** y en **press_key** con Intro, apunta al elemento que tiene el foco cuando no existe marca para él (nunca un marco); **scroll** con *hover* posa el puntero sobre un elemento marcado para que lo que la página dibuja al pasar el puntero reciba marcas.

**wait**
:   Esperar la carga de la página, un texto o un elemento. Como **scroll**, se rechaza en una pestaña que muestra un sitio que el operador no ha admitido, sea lo que sea lo que se espere.

**save_evidence**
:   Guardar una captura en el directorio cifrado.

**save_page**
:   Guardar todo el contenido de una página, o una conversación de AI Studio o de Qwen, en el directorio cifrado: el servidor desplaza la página de arriba abajo y escribe un archivo, `markdown` por defecto o `html`, sin que el texto pase por el modelo. `region`, con los valores de `observe`, guarda un solo *landmark* de la página: `main` deja fuera el menú y el historial de un sitio. El resultado da la ruta, el tamaño, el número de turnos y dice si el archivo está entero (con la razón y el número de caracteres que faltan cuando no lo está), nunca el texto. El valor de un campo, un texto oculto y el contenido de un marco de otro origen nunca se escriben.

**upload_file**
:   Poner un archivo del depósito del operador (`depot/` del directorio cifrado) en un campo de archivo de una página, tras una ventana de confirmación que nombra el archivo, su tamaño, el comienzo de su huella, el sitio y el destino del formulario. El modelo nunca lee el archivo y nunca recibe su ruta; un archivo por llamada (`limits.upload_max_bytes` puede limitar su tamaño).

**hand_over**
:   Entregar una pestaña al operador para un paso que le corresponde (un código que ha recibido, un desafío visual, un consentimiento). Una ventana del servidor nombra el sitio y la razón que da el modelo; el navegador solo viene delante cuando el operador pulsa **Mostrar la pestaña**. Hasta que el operador responda, todas las herramientas rechazan esa pestaña. La respuesta es `done`, `declined` o `timeout`, nunca lo tecleado. Necesita `kdialog` o `zenity` y una pantalla.

Cada resultado llega como texto y como `structuredContent`, que el esquema de salida de la herramienta describe. Solo corre un gesto a la vez en una pestaña (`gesture_in_progress`) y solo hay una ventana de confirmación abierta a la vez; una llamada que el cliente abandona no hace nada más; un clic o una tecla que puede haber enviado algo no se repite sobre ese elemento antes de observar la pestaña (`gesture_already_executed`). El cliente que ejecuta código sobre las herramientas se describe en la sección 2.2 de la guía del operador.

# ASISTENTE DE INSTALACIÓN

**mcp-server-diwall-browser-setup** es un programa aparte, que el operador ejecuta en una terminal. El servidor nunca monta, desmonta ni crea nada; ningún módulo del servidor importa el asistente. El asistente pasa la terminal a **gocryptfs**(1) y nunca lee, guarda ni transmite la contraseña. Sus mensajes siguen la clave *language* del perfil del operador y luego la configuración regional de la sesión; sus códigos están en inglés. Sin subcomando, ejecuta **check**. La instalación del paquete termina con un mensaje, en el idioma del sistema (inglés cuando no es francés, alemán, español ni chino simplificado), que nombra los dos caminos hacia el nivel normal: la entrada del menú «Diwall MCP: proteger mi equipo» y **mcp-server-diwall-browser-setup normal**. Ese mensaje solo dice: el script del final de la instalación se ejecuta sin usuario ni pantalla, no abre nada y no cambia nada en el equipo.

**check** [**\--json**]
:   Lee la máquina y no cambia nada; no necesita ni terminal ni contraseña. Informa del mecanismo (**gocryptfs** en Linux), de **fusermount3**, de `/dev/fuse`, del comando de instalación del gestor de paquetes (`apt`, `dnf`, `zypper` o `pacman`) cuando algo falta, de los volúmenes **gocryptfs** cerrados que encuentra en los lugares habituales, de los volúmenes montados de otro tipo (LUKS, eCryptfs, EncFS, CryFS), que el servidor no admite, del perfil del operador y del estado de su volumen, de los navegadores encontrados (con el comando que instala uno cuando no hay ninguno), del área de intercambio, presente o ausente (su cifrado no está determinado), de la terminal y de la pantalla, dice en una línea si el nivel normal está establecido (la cuenta `diwall-mcp` existe o no), con el comando y la entrada del menú que lo establecen, y termina con el siguiente comando. **\--json** imprime el mismo informe en una línea, el nivel bajo `level`.

**isolation** [*CUENTA*] [**\--port** *PUERTO*] [**\--json**]
:   Lanzado desde la cuenta del modelo, de solo lectura: prueba las diez vías por las que un modelo alcanza un secreto (directorio cifrado, perfil del navegador, puerto de depuración, un oyente en lugar del navegador, perfil y unidad del servidor, diario, ventana de confirmación, memoria, teclado y archivos de arranque, administración) y dice para cada una `closed by the kernel`, `closed by the server`, `open`, `not measurable from here` o `not applicable`, luego el nivel alcanzado. *CUENTA* es la cuenta bajo la que corre el servidor (`diwall-mcp` si existe, si no la cuenta actual). No escribe nada, no pide ninguna contraseña, no lanza ningún **sudo**.

**normal** [**\--retirer** | **\--remove**] [**\--pause**]
:   Pone el nivel normal desde un equipo de partida, o lo retira. Pide un terminal, una cuenta administradora y un sistema
    Debian, Ubuntu o derivado; dice en tres líneas el nivel que tiene, el nivel buscado y lo que cambia en el día a día, lista
    lo que va a crear (la cuenta `diwall-mcp`, su directorio cifrado, el acceso de esa cuenta a su pantalla, el puente hacia
    el servidor, la regla que cierra el puerto de depuración a toda otra cuenta, su navegador), pide su acuerdo, juega ocho
    pasos anunciados y termina con el informe de **isolation** y la línea para el cliente MCP. **sudo** y **gocryptfs** piden
    ellos mismos sus contraseñas; el comando no lee, no guarda ni transmite ninguna. Ejecutado de nuevo, continúa donde se
    detuvo. **\--retirer** deshace exactamente lo que hizo, después de que escriba una palabra que él da, pues se borra el
    directorio cifrado. **\--pause** espera la tecla Intro al final. Los mensajes siguen el idioma del perfil y luego el del sistema (inglés,
    francés, alemán, español, chino simplificado), y el comando escribe el idioma de su sesión en el perfil de la cuenta reservada. La entrada del menú «Diwall MCP: proteger mi equipo» lo lanza.

**create** [**\--temporary**]
:   Crea un volumen, los directorios del servidor en modo 700 y el perfil del operador, escrito solo una vez visto el volumen montado, con los ajustes de una instalación nueva (todo sitio, sin ventana de confirmación, sin tope: véase el perfil del operador). **\--temporary** crea el volumen bajo `$XDG_RUNTIME_DIR`, que debe ser memoria, y rechaza en otro caso. Sin ella el volumen es `~/Vaults/Main.enc`, abierto en `~/Vaults/Main`. En un procesador sin instrucciones AES, el volumen se crea con la opción `-xchacha` de **gocryptfs**.

**create** **\--crypt-dir** *DIRECTORIO* **\--mount-dir** *DIRECTORIO* [**\--browser** *FAMILIA*]
:   Lo mismo, para otras rutas absolutas. Un *DIRECTORIO* que ya contiene un volumen **gocryptfs** se abre, no se inicializa. *FAMILIA* es `chrome`, `chromium`, `brave` u `opera`; por defecto, la primera encontrada. Un perfil cuyo volumen está abierto, cerrado pero presente o ilegible nunca se sustituye; las rutas del volumen de un perfil cuyo volumen ha desaparecido o no es **gocryptfs** se sustituyen, y se conservan sus sitios.

**open**
:   Abre el volumen del perfil del operador.

**browser**
:   Inicia el navegador sobre el perfil guardado en el volumen abierto, desligado de la terminal, con `--user-data-dir` y `--remote-debugging-port`. Rechaza si el volumen no está abierto, y rechaza (`profile_dir_of_another_browser`) un directorio de perfil que lleva la marca de otro producto distinto de la familia declarada, como el `Local State` de Opera en un directorio declarado `chromium`. No necesita terminal ni lee ninguna contraseña: un modelo que tiene shell lo inicia él mismo. Espera después el puerto de depuración (diez segundos, cuarenta con un perfil nuevo de Google Chrome) y dice cuándo responde o por qué puede no responder: con un perfil nuevo, Google Chrome muestra primero sus términos de uso y mantiene cerrado el puerto hasta que el operador los acepte, y el servidor nunca los acepta en lugar del operador. El navegador se inicia con `--password-store=basic`. La salida termina con los dos pasos que quedan.

**close**
:   Detiene el navegador, espera a que termine y después desmonta con `fusermount3 -u`, nunca de forma diferida; con Opera, detiene también el asistente de actualización que Opera lanza al cerrarse. Un volumen de ensayo se destruye.

**permissions** [**\--show** | **\--mode** *MODO* | **\--site** *ORIGIN* **\--mode** *MODO* | **\--example** **account-that-matters**]
:   Dice el ajuste de permisos vigente en lenguaje corriente y lo configura. Sin opción, en una terminal, propone tres opciones, `Free` (Libre), `Ask me before acting` (Preguntar antes de actuar) y `Read only` (Solo lectura), para todos los sitios y luego sitio por sitio, o «como el resto»; copia el perfil a `profile.json.bak-<date>`, lo escribe por sustitución y vuelve a decir lo que pasará sin ventana. `Free` escribe lo que escribe una instalación nueva, acuse incluido. **\--show** no escribe nada y no pide terminal. **\--mode** *MODO* (`manual`, `read_only` o `dont_ask`) endurece sin preguntar. La única forma sin terminal que abre algo es **\--site** *ORIGEN* **\--mode** `accept_submits` o `session`, para un origen exacto: escribe la regla de ese sitio tras copiar el perfil a `profile.json.bak-<date>`, no escribe el acuse (el servidor sigue en `manual` hasta que el operador acepta la ventana que abre el primer gesto afectado) y rechaza `bypass`, `"*"`, un comodín, más de un sitio y un perfil que dejaría pasar sin ventana un pago, una eliminación o un cambio de secreto (`site_not_exact`, `one_site_only`, `red_list_open`). **\--example** **account-that-matters**, en un terminal, pide los sitios que admitir, dice en una frase cada uno de los cambios y, cuando el operador teclea la palabra que pide, copia el perfil y lo escribe: solo esos sitios, una ventana antes de cada envío, pregunta de una página, archivo, pago, eliminación y cambio de secreto, con dos respuestas, y ningún bloque `limits`, de modo que cada tope vuelve al valor de un perfil que no lo escribe (`no_terminal`, `example_no_site`).

**allow** *DIRECCIÓN*
:   Añade un sitio a `allowed_origins` del perfil del operador, para un perfil con `strict` o `discovery`, sin editar JSON. Una dirección entera se reduce a su origen, un sitio que ya figura en la lista no se escribe dos veces, un comodín de subdominio, un nombre de usuario o un esquema distinto de `http` y `https` se rechazan (`invalid_origin`). Exige un terminal (`no_terminal` si no), no reescribe nada más del perfil y deja la política de orígenes como está; el servidor lee el sitio en su siguiente llamada.

**language** *CÓDIGO*
:   Escribe la clave *language* del perfil del operador (`auto`, `en`, `fr`, `de`, `es` o `zh`), el idioma del asistente, de los rechazos del servidor, de las marcas de una página guardada y de la ayuda de **mcp-server-diwall-browser-credential-create**. Si el perfil ya la tiene, no se reescribe; el archivo se sustituye de forma atómica en modo 600 y el servidor lo lee en su siguiente llamada.

**create**, **open**, **close** y **allow** rechazan con `no_terminal` cuando no tienen terminal, y **permissions** sin opción también. Un rechazo es una línea, `refused CODE: message`, en la salida de error; los códigos están en la guía del operador.

# PERFIL DEL OPERADOR

El servidor vuelve a leer el perfil del operador en cada llamada: un cambio surte efecto sin
reiniciar. Es un archivo JSON que se busca en `$XDG_CONFIG_HOME/mcp-server-diwall-browser/profile.json`,
o en `~/.config/mcp-server-diwall-browser/profile.json` cuando `XDG_CONFIG_HOME` no está definida,
o en la ruta absoluta que indica la variable `MCP_DIWALL_BROWSER_PROFILE`. El archivo tiene modo
600 y su directorio modo 700; de lo contrario el servidor lo rechaza (`profile_invalid`). El
archivo no contiene ningún secreto. Una clave que esta versión no conoce también se rechaza, nunca se ignora: el mensaje nombra la clave y su lugar, la versión del servidor, dice que la clave puede venir de una versión más reciente y da el comando **mcp-server-diwall-browser-setup check**, que da el esquema completo que esta versión lee.

`schema_version`
:   Siempre `1`.

`secrets_dir`
:   El lugar donde está abierto el directorio cifrado (ruta absoluta).

`secrets_crypt_dir`
:   El directorio cifrado en el disco (opcional).

`allowed_origins`
:   Los sitios que el servidor lee, en los que actúa y a los que va: orígenes, o comodines de subdominio como `https://*.example.invalid`. Con la política `strict`, no se abre ninguna otra dirección, y de cualquier otra página solo se devuelve el origen.

`origin_policy`
:   `strict` (lo que hace un perfil sin la clave; una instalación nueva escribe `open`), `discovery` (el operador responde a una ventana por cada origen que la lista no contiene: `Do not allow`, `This time only`, `While the browser is open` o `Always`) u `open` (todo sitio público; las direcciones y los nombres locales siguen en la lista salvo que `open_local` sea `true`; el puerto de depuración del navegador sigue rechazado). `check_destinations` (`true` cuando falta): una escritura de una página hacia un sitio fuera de la lista pide una ventana; con `false`, su decisión se refiere al sitio de la pestaña. Con `discovery`, la ventana precede a la llegada del modelo a una dirección, y un rechazo vale para la sesión. Cualquier otro valor se rechaza.

`confirm_each_change`
:   Orígenes de `allowed_origins` en los que cada cambio pide una confirmación.

`local_model_origins`, `declarations`
:   Declaraciones del operador, que **status** muestra y que no sirven para nada más.

`browser`
:   `family` (`chrome`, `chromium`, `brave` u `opera`), `profile_dir` (el `--user-data-dir` del perfil propio) y `debug_port` (de 1024 a 65535, 9222 por defecto).

`limits`
:   `min_action_delay_ms` (250 por defecto), `max_actions_per_session` (1000), `max_pages_per_session` (200) y `max_unprompted_per_hour` (30: los gestos distintos de `edit` que pasan sin ventana en una hora deslizante); los valores entre paréntesis valen cuando falta la clave, `0` significa sin tope, y una instalación nueva escribe `0` en los tres. Un tope alcanzado nombra la clave que hay que subir en `server.error.limit_key`; subirla actúa en la llamada siguiente. Cualquier otro límite de tamaño, número, duración o anchura es también una clave de `limits`: una instalación nueva no pone ninguno en tamaños ni números y conserva algunas protecciones; la guía del operador, sección 5, los da todos.

`upload_dir`
:   El depósito de archivos que **upload_file** puede enviar: una ruta absoluta dentro del directorio cifrado, `depot/` del directorio del servidor por defecto (opcional).

`label`
:   El nombre del perfil, letras minúsculas, cifras o `-`, al final del título de cada ventana y en los rechazos y **status** (opcional).

`permissions`
:   `mode`, lo que el servidor hace con un gesto que detecta: `read_only`, `manual` (cuando falta; una instalación nueva escribe `bypass`), `accept_submits`, `session`, `dont_ask` o `bypass`; `rules`, reglas que dan a un sitio su propio modo (`origins`, después `mode`, o listas de categorías `allow`, `ask`, `ask_once` y `deny`); un ajuste que quita ventanas solo actúa tras el acuse del operador (la guía, sección 5), salvo que `require_ack` sea `false`, como lo escribe una instalación nueva; `wait_s`, cuánto espera una ventana de confirmación, de 0 a 86 400 segundos (0, por defecto: hasta que responde el operador); `notify_command`, un programa que se inicia al abrirse una ventana, como una lista cuyo primer elemento es una ruta absoluta (opcional). El programa debe pertenecer al operador o a root, y ni él ni su directorio pueden ser modificables por el grupo u otros.

Una clave que configurase las acciones bloqueadas (pago, eliminación) se rechaza: solo el código
decide qué está bloqueado. La guía del operador da un ejemplo completo.

# CONFIRMACIÓN

La ventana se abre para los gestos que su ajuste de permisos hace preguntar: un perfil sin la clave `permissions`, `Ask me before acting` o una regla. Una instalación nueva no pregunta nada.

Antes de un pago, una eliminación irreversible o un cambio de secreto, antes de un envío que declara el modelo (`submit`), antes de cada archivo que envía **upload_file**, y antes de cada cambio en un
origen de `confirm_each_change`, el servidor abre, mediante **kdialog** o **zenity**, una ventana
titulada «Diwall MCP — <categoría>» (y el `label` del perfil). Su primera línea dice en qué sitio quiere actuar el asistente.
 Sus respuestas son `Do not allow` (no permitir, la respuesta por defecto: Intro, Escape, una ventana cerrada; `confirmation_denied`), `This time only` (solo esta vez), `While the browser is open` (mientras el navegador esté abierto: todo gesto en ese sitio pasa sin ventana hasta que se detienen el navegador o el servidor) y `Always` (siempre: el servidor escribe en el perfil, tras una copia de seguridad, la regla `{"origins": ["…"], "always": true}` de ese sitio; ninguna herramienta que el modelo invoque la escribe). Solo se ofrecen las dos primeras cuando una lista `ask` de una regla o `confirm_each_change` retiene la ventana, en el límite de la hora, mientras un ajuste espera su acuse y en el formulario del cliente. La ventana espera la respuesta del operador, o `permissions.wait_s` segundos cuando el perfil lo fija (`confirmation_expired`); una llamada que el cliente abandona la cierra. Un modo o una regla puede dejar pasar un gesto sin ventana, o rechazarlo sin ella (`permission_denied`); la guía del operador da los modos. `permissions.notify_command` se inicia al abrirse una ventana, con
`DIWALL_MCP_LABEL`, `DIWALL_MCP_ORIGIN`, `DIWALL_MCP_CATEGORY` y `DIWALL_MCP_WAIT_S`. Necesita
una pantalla en el entorno del servidor (`DISPLAY` o `WAYLAND_DISPLAY`); **status** indica el canal
en `confirmation_channel`.

El servidor retiene además, desde justo antes de un clic, una tecla, la elección de una opción o la respuesta a un diálogo y hasta medio segundo después de que la página se calla (tres segundos como máximo), las peticiones que escriben (todo método distinto de **GET**, **HEAD** y **OPTIONS**, una baliza, un formulario que hace POST): reciben una decisión para el gesto, como un envío declarado (`submit`), lo haya declarado o no el modelo, y fallan del lado del navegador cuando el operador rechaza. Una escritura hacia un origen fuera de `allowed_origins` pide una ventana en todos los modos, `bypass` incluido (`The page also sends information to: …`, que nombra su host), salvo para un sitio al que el operador haya respondido `While the browser is open` o `Always`, y con `check_destinations` `false`. El resultado y el diario llevan `write_detected`, `write_to_unlisted_origin` y `declared_category_contradicted`, y `destinations`, que nombra a dónde van las escrituras (`unlisted`, `listed`, `more`: solo los orígenes, cuatro como máximo, los demás contados), también bajo `permissions.last_request` de **status**. Una petición **GET** no se retiene, ni una petición **POST** que solo lee (una consulta GraphQL que la página declara y envía a su propio origen, fuera de un sitio puesto en `read_only`); **fill**, **scroll** y **wait** tampoco. El resultado de un gesto dice si llegó a la página (`executed`) y, si llegó, lo que salió del navegador (`effect`: `sent`, `not_sent`, `partial`, `unknown` o `none_seen`) y lo que respondió el sitio (`answer`: `answered`, `rejected`, `failed` o `none_seen`); cada línea de `write_detail` termina con el estado de sus peticiones, `sent`, `failed` o `interrupted`, y el código de respuesta cuando se vio. Una escritura que un service worker envía él mismo no se retiene ni se ve; lo que sale por un WebSocket o un trabajador compartido no se retiene, y `effect` dice entonces `unknown`.

# CREACIÓN DE CREDENCIALES

**mcp-server-diwall-browser-credential-create** escribe un archivo de credenciales cuya contraseña genera, en su propio proceso, y
no la muestra en ningún sitio. Ejecútelo usted mismo, en su shell, con el directorio cifrado abierto.

**\--name** *NOMBRE*
:   Nombre del nuevo archivo, que pasa a ser `NOMBRE.json` en el directorio `credentials/`. Un nombre ya en uso se rechaza.

**\--origin** *ORIGEN*
:   Un origen completo y exacto (`https://host`, con puerto si no es el predeterminado, sin ruta). Obligatorio; puede repetirse.

**\--username** *VALOR*
:   El nombre de usuario de la cuenta.

**\--generate-password**
:   Obligatorio. Genera una contraseña de 32 caracteres. Nunca se da una contraseña en la línea de comandos.

**\--help**
:   Imprime el uso y termina con 0.

Escribe `created: NOMBRE` en su salida estándar, no abre ninguna conexión y escribe el archivo en modo 600.

# IMPORTACIÓN DE CREDENCIALES

**mcp-server-diwall-browser-credential-import** convierte un archivo de credenciales de otro
formato, guardado en el directorio cifrado abierto, en un archivo que el servidor lee, dentro de su
propio proceso y sin mostrar ningún valor. Ejecútelo usted mismo, en su shell, con el directorio
cifrado abierto.

**\--source** *ARCHIVO*
:   Ruta absoluta del archivo antiguo, dentro del directorio cifrado. Obligatoria con **\--name**, salvo que se indique **\--source-dir**.

**\--name** *NOMBRE*
:   Nombre del archivo nuevo, que pasa a ser `NOMBRE.json` en el directorio `credentials/`.

**\--origin** *ORIGEN*
:   Un origen completo (`https://host`, con puerto si no es el predeterminado). Puede repetirse. Sin ella, cada host del archivo antiguo pasa a ser `https://host`.

**\--source-dir** *DIRECTORIO*
:   Ruta absoluta de un directorio de archivos antiguos; cada archivo que termina en `.json` se convierte por turno. Excluye las tres opciones anteriores.

El comando escribe una línea JSON por archivo en su salida estándar. Solo se trasladan el nombre de
usuario y la contraseña; un segundo factor no. No sobrescribe nada y no elimina nada.

# ENTORNO

`MCP_DIWALL_BROWSER_PROFILE`
:   Ruta absoluta del perfil del operador, en lugar del lugar habitual.

`XDG_RUNTIME_DIR`
:   Donde el asistente de instalación guarda un volumen de ensayo: memoria, destruida al apagar la máquina.

`XDG_CONFIG_HOME`
:   Base del lugar habitual del perfil del operador.

`DISPLAY`, `WAYLAND_DISPLAY`
:   La pantalla en la que se abre la ventana de confirmación.

# PAQUETES

El servidor se entrega en paquetes nativos, que se instalan desde la carpeta que contiene el archivo descargado:

Debian 12, 13 y 14, Ubuntu 24.04 y 26.04
:   `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb`

Fedora 44
:   `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm`

openSUSE Leap 16.0
:   `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm`

Arch Linux
:   `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst`

El paquete de esta versión se instaló y se probó en una máquina virtual con su escritorio en Debian 12, 13 y 14, Fedora 44, openSUSE Leap 16.0 y Arch Linux, y en una Raspberry Pi 4 (ARM de 64 bits, Debian 13); en Ubuntu 24.04 y 26.04, la instalación y la desinstalación se comprueban en un contenedor. Ubuntu 22.04 no es compatible: su Python es anterior a 3.11.

# ARCHIVOS

`/usr/bin/mcp-server-diwall-browser`, `/usr/bin/mcp-server-diwall-browser-credential-create`, `/usr/bin/mcp-server-diwall-browser-credential-import`, `/usr/bin/mcp-server-diwall-browser-setup`
:   Los cuatro comandos.

`/usr/lib/mcp-server-diwall-browser`
:   El programa y su entorno virtual de Python, que el paquete crea en la instalación y para lo cual necesita una conexión de red.

`/usr/share/doc/mcp-server-diwall-browser/examples/`
:   Perfiles de ejemplo completos: libre, como la versión 0.0.2, como la versión 0.0.1, y para una cuenta en la que un error cuesta algo.

`/usr/share/doc/mcp-server-diwall-browser/es/OPERATOR_GUIDE.md`
:   La guía del operador: instalación, navegador, directorio cifrado, perfil, credenciales y códigos de rechazo.

`/usr/share/doc/mcp-server-diwall-browser/OPERATOR_GUIDE.md`
:   La misma guía en inglés, el idioma de la fuente.

`~/.config/mcp-server-diwall-browser/profile.json`
:   El perfil del operador.

*secrets_dir*`/mcp-server-diwall-browser/`
:   Lo que el servidor escribe, solo en el directorio cifrado abierto: `credentials/`, `browser-profile/`, `journal/operations.jsonl`, `evidence/`, `downloads/` y `run/tabs.json`. También crea allí `depot/`: usted deja en él los archivos que **upload_file** puede enviar.

# CÓDIGO DE SALIDA

**mcp-server-diwall-browser** termina con 0 cuando el cliente MCP cierra su entrada. El rechazo de
una herramienta es un resultado con un código que se devuelve al cliente, no un código de salida.

**mcp-server-diwall-browser-credential-create** termina con 0 cuando se escribe el archivo y con 1 en caso contrario, tras escribir una
línea `error: CODE` en su salida de error.

**mcp-server-diwall-browser-credential-import** termina con 0 cuando se traslada cada archivo y con
1 en caso contrario, tras escribir una línea `error: CODE` en su salida de error.

**mcp-server-diwall-browser-setup** termina con 0 cuando el comando está hecho, con 1 tras un rechazo, que escribe como una línea `refused CODE: message` en su salida de error, y con 2 cuando su línea de comandos no se entiende.

# VÉASE TAMBIÉN

**gocryptfs**(1), **fusermount3**(1), **kdialog**(1), **zenity**(1)

Proyecto: <https://github.com/RonanDavalan/mcp-server-diwall-browser> y
<https://mcp-diwall.davalan.fr>

# AUTOR

Ronan Davalan. Los demás colaboradores figuran en `CONTRIBUTORS.md`.
