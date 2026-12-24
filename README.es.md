# Talos's Hoard

La sonda de solo lectura `talos_link_health` comprueba la conexión HTTP autenticada del agente sin argumentos ni activar capturadores.

La memoria y la salud de tu ordenador en un único proceso local: historial de pantalla, portapapeles, actividad, audio y reuniones, vigilancia de servicios y espacio en disco.

## Qué es

Talos's Hoard registra lo que ocurre en tu PC y responde preguntas sobre ello: qué había en pantalla, qué copiaste, en qué trabajaste, qué se dijo en una reunión, qué servicio se cayó y por qué, y qué está llenando tu disco. Funciona en local, guarda sus datos en tu máquina y lo expone todo a un asistente por MCP.

Se organiza en seis módulos independientes. Cada módulo está **apagado en el primer arranque**: abrir la app o descubrir sus herramientas MCP no inicia ningún recolector, vigilante, modelo ni escáner. Un interruptor explícito activa un módulo; desactivarlo detiene sus procesos antes de cerrar su base de datos. Tus elecciones se conservan. El portapapeles puede funcionar mientras la captura de pantalla, la actividad y el audio siguen apagados.

La portada de Funciones enlaza directamente las investigaciones y sesiones recientes de los módulos activos.

## Módulos y qué hacen

| Módulo | Qué cubre |
| --- | --- |
| Pantalla | Capturas, OCR, búsqueda visual y de texto completo, fotogramas similares, línea temporal, actividad por aplicación, exclusiones, modo privado, importación y vigilancia de carpetas, fotogramas fijados, exportaciones y retención |
| Portapapeles | Historial de texto e imágenes, detección de tipo, OCR, búsqueda, favoritos, editar, borrar y restaurar, copiar, paquetes |
| Actividad | Ventanas en primer plano, gestión de inactividad y bloqueo, archivos recientes, commits de Git, proyectos, clasificaciones, reglas de privacidad, resúmenes, exportaciones y recuerdo entre módulos |
| Audio | Grabación de micrófono y sistema, importación de archivos, transcripciones en directo, búsqueda, notas, etiquetas, exportaciones, actas de reuniones, capítulos, voz a texto compartida con respaldo GPU/CPU |
| Servicios | Comprobaciones de salud, incidencias y causas probables, registros, historial de GPU, bus de eventos, incidencias de trabajos, comprobaciones de sitios, DNS, certificados y dominios, auditorías SEO/GEO programadas, avisos, políticas de reinicio |
| Disco | Escaneo y árbol de espacio, puntos calientes, archivos más grandes y antiguos, estadísticas por extensión, limpieza, salvaguardas de papelera y borrado permanente, scripts, división en ZIP, gestión de copias de modelos |

Las interfaces nativas están en `/screen/`, `/clipboard/`, `/activity/`, `/audio/`, `/services/` y `/disk/`, y comparten el tema Hoard y el copiloto de Faustus.
Abrir por URI: el manifiesto declara `x-family.open`, así que el hub abre un acta final (`hoard://talos/digest/meeting-<sesión>`) en su sesión de `/audio/#/sesiones/<sesión>`, y un resumen de sesión de trabajo o un procedimiento publicados (`digest/session-<id>`, `procedure/procedure-<id>`) en la página de memoria central con esa entrada marcada (`/static/knowledge.html?entry=<tipo>:<id>`).

**Pantalla**
- Captura pantallas con OCR, que se pueden buscar por texto y por parecido visual, con el día como una tira de ventanas sobre la lista de sus sesiones, actividad por aplicación, exclusiones, modo privado y reglas de retención; puedes pausar, borrar un intervalo, importar capturas o vigilar una carpeta.

**Portapapeles**
- Historial de texto e imágenes con detección de tipo y OCR, búsqueda, favoritos y restauración.
- La lista tiene al lado la copia a la vista: su texto o su imagen, su etiqueta, de dónde vino y copiarla otra vez.
- **Reunir** combina hasta 20 recortes en un texto con avisos de origen y fecha, el separador que elijas, copia o descarga TXT; las selecciones pueden guardarse con nombre.
- Con dos copias marcadas, **Comparar** muestra la diferencia literal por líneas. Mirar una copia nunca la cambia.

**Actividad**
- Las ventanas en primer plano, los archivos recientes y los commits de Git forman una línea temporal de proyectos con resúmenes y exportaciones.
- **Proyectos -> Retomar** lee las ventanas, aperturas de archivos y commits registrados de un proyecto durante un intervalo hacia atrás, para continuar donde lo dejaste. Un intervalo vacío significa que no hay evidencia registrada, no que no hubo trabajo.
- Borrador de **pantalla a procedimiento**: las ventanas, recortes, capturas y archivos de un intervalo se segmentan en pasos con evidencia, entradas con nombre (los valores que parecen secretos se enmascaran), salidas y una lista de incógnitas. Es un borrador para que una persona o un agente lo verifique y nunca ejecuta nada.

**Audio**
- **Una reunión grabada**: su página reproduce el sonido, a la velocidad que elijas, junto a los capítulos, el acta y la transcripción; bajo el reproductor cada voz tiene una pista que enseña cuándo habla, y otra enseña las ventanas, copias y archivos de la reunión. **Corregir** en una línea cambia lo que dice o quién lo dice, o la quita, con deshacer; **Voces**, encima de la transcripción, pone nombre a cada voz en toda la sesión, las separa y lo deshace. **Importar transcripción**, en Sesiones, admite un fichero SRT, VTT o de texto.
- **Lo que había en pantalla**: las capturas, copias y archivos que los otros módulos guardaron durante una grabación se colocan sobre ella (`meeting_moments`, `GET /api/meetings/<sesión>/moments`), también con esos módulos apagados. El bloque **En pantalla** de la sesión enseña la captura del momento que se escucha, cada ventana con su segundo y lo que se copió o abrió; cada acuerdo enseña la ventana que había delante al decirlo, y la vista previa que otras apps ven de la grabación trae una captura por capítulo.
- **El acta se cambia donde se lee**: resumen, decisiones, preguntas y participantes (**Editar acta**), y cada acuerdo con responsable, para quién, fecha, hecho o no, la frase de la que sale, añadir y quitar con deshacer.
- Lo que quedó pendiente de reuniones anteriores aparece bajo el formulario de Grabar para tacharlo.
- Transcripción en directo y final del micrófono y del audio del sistema, importación y exportación, búsqueda, notas y etiquetas.
- Dos motores de voz a texto: faster-whisper (el preciso, GPU cuando la hay) y Whistle, un modelo de unos 17 MB para CPU que reconoce español, inglés, alemán, francés, italiano, neerlandés y polaco y resuelve un audio corto en décimas de segundo. En Ajustes se elige el motor (`auto`, `whisper`, `whistle`) y cuántos segundos van primero a Whistle; `transcribe_file` acepta `engine` por trabajo y `transcribe_engines` dice qué hay disponible. Whistle se instala aparte (`pip install cactus-compute`).
- La limpieza de eco elimina las líneas del micrófono que solo repiten lo que dijo la otra pista; las reuniones de tres minutos o más se dividen en capítulos con el modelo global, visibles en la página de la sesión, en la forma de onda, en el acta y en las exportaciones.
- En la página de una sesión, J, K y L (fuera de un campo) retroceden diez segundos, reproducen o pausan y avanzan diez; con la forma de onda enfocada, las flechas mueven cinco segundos.
- **Reunión a requisitos**: cada frase se corta en cláusulas y se etiqueta con reglas lingüísticas en español e inglés como compromiso firme (responsable, contraparte y día solo cuando las palabras lo dicen), propuesta, pregunta abierta, decisión o requisito, cada una con la pista exacta y el segmento de audio de origen. «Podríamos», «quizá» y todo condicional son propuestas, nunca compromisos. Los elementos pueden vincularse a una referencia de encargo y exportarse como Markdown, JSON o como compromisos para la app de personas.
- Un banco de transcripción ejecuta grabaciones con guion conocido por el motor configurado y puntúa palabras encontradas, lado correcto, eco filtrado y líneas inventadas.
- **Buscar** encuentra palabras en todas las sesiones o en una.
- **Seguimiento de reuniones** reúne las acciones y preguntas de las actas finales. Filtra por proyecto o estado, permite resolver o reabrir un pendiente y lleva a su evidencia o sesión.
- En **Reuniones y procedimientos**, puedes enviar a People los compromisos firmes de la sesión, ver cuántos se importaron o quedaron por revisar y abrir los elementos creados.
- **Cerrar una reunión**: cada acción del acta con responsable y día es un compromiso con una identidad que conserva al corregirlo y en cada versión nueva del acta, y la dirección `hoard://talos/minutes/<sesión>#action:<id>`, que abre el acta en ese punto, en su frase y su segundo. **Enviar N compromisos a Kafka y People** (o `minutes_commitments_send`) lo convierte en un plazo de Kafka y en una cita de People, unida al contacto que nombra. Repetir el envío tras perder la respuesta reutiliza las mismas peticiones y no crea nada nuevo. Si corriges el responsable, la fecha o el texto (**Guardar corrección**, `minutes_action_correct`, `minutes_action_set_due`), cambian el mismo plazo y la misma cita; sin responsable o sin día se cancelan; si lo mueves en Kafka o en People, avisan a Talos (`agenda_apply_change`), que actualiza el acta y la otra app. Cada acción indica si su plazo y su cita están al día y los abre.
- **Separar las voces** (`scribe_voices`): la otra parte de una llamada, o una grabación de una sola pista, pasa a ser «Voz 1», «Voz 2»…, y la frase en la que cambia quien habla se corta ahí. Si una voz se parece a la de alguien que ya nombraste, lo pregunta («¿Voz 2 es Marta? 72 %») y no lo escribe por su cuenta; con decirlo una vez basta para las grabaciones siguientes. Lo hace Boltagon en este equipo, sin internet, al acabar una reunión o cuando lo pides; se puede deshacer y el acta sigue a los nombres.
- **Corregir la transcripción**: arregla lo que dice una línea, quítala o recupérala, y pon a cada voz su nombre en toda la sesión (`scribe_correct`, `scribe_speaker`). La búsqueda, las exportaciones, las citas y las actas nuevas usan el texto corregido.
- **Importar una transcripción** (`scribe_import_transcript`): SRT, WebVTT o texto (`[mm:ss] Nombre: palabras`, `Nombre: palabras`) pasa a ser una sesión con sus voces y sus tiempos, lista para acta, capítulos y búsqueda.
- **Cambios aparte**: un agente que abre una propuesta (`proposal_open`, o `X-Hoard-Mode: propose` en una herramienta normal) cambia el acta, la transcripción, los nombres, las notas o las etiquetas sin tocarlos. Cada cambio espera a que se conserve, se descarte o se deshaga, en la página de la sesión o con las herramientas de propuestas. Volver a escribir el acta con el modelo llega igual: solo lo que difiere.
- **Versiones del acta**: cada reescritura, importación o corrección es una versión numerada con lo que cambió en cada acuerdo (`minutes_revision_get`). Una versión nueva reconoce los acuerdos que continúa, conserva lo corregido a mano y mueve los plazos ya enviados; lo que retira se cancela al volver a enviar. **Archivar en un expediente de Kafka** (`minutes_archive`) guarda cada versión como documento del expediente de la reunión, enlazada con la anterior.
- **Importar acta** (`meeting_import`): la última reunión del modo reunión de Baird, su carpeta (`events.jsonl`, `frames/` y el acta) o un Markdown revisado se convierten en una sesión con transcripción, acuerdos, responsables, fechas, rectificaciones, tramos que faltan y la imagen de cada momento. La misma reunión otra vez es una versión nueva de la misma sesión. Otras apps entregan intervalos con `minutes_from_segments`.

**Servicios**
- Comprobaciones de salud, incidencias con causas probables, registros, historial de GPU y VRAM, disponibilidad, políticas de reinicio, lista de vigilancia, detección de reinicios y un registro de auditoría de las llamadas de agentes.
- **Las Sparks con este equipo apagado**: lo que la app que las cuida reinició, volvió a cargar o no pudo arreglar llega con el hub y queda como incidencias con sus horas de verdad. Si Talos vio la misma caída, es una sola incidencia.
- El detalle de una incidencia ofrece una **cronología** con la apertura y el cierre, servicios relacionados, muestras de GPU, registros y acciones. Desde cada entrada puedes ir a su evidencia.
- Sitios públicos: disponibilidad, certificados TLS, caducidad de dominios y DNS. Un sitio puede activar una auditoría SEO/GEO programada (`seo_interval_h`, de 1 a 720 horas): la primera con éxito es la referencia, las siguientes se comparan con la anterior y con la referencia, y una caída de puntuación o un hallazgo crítico nuevo genera un aviso en el bus de la familia. Las categorías que no se pudieron medir nunca cuentan como empeoramiento.

**Disco**
- Escaneos con árbol y mapa de árbol (navegable con teclado), puntos calientes, archivos más grandes y antiguos, un catálogo de basura, búsqueda de archivos, explicación de carpetas, scripts de limpieza, borrado a la papelera o permanente con salvaguardas, división en ZIP y gestión de copias de modelos.

- **Comparar escaneos** guarda una referencia para cada carpeta raíz y compara un escaneo posterior por tamaño total, carpetas de primer nivel y extensiones. Permite abrir una carpeta que sigue presente desde la lista de cambios.

**Recuerdo entre módulos**
- El recuerdo consulta pantalla, portapapeles y audio a la vez dentro de este proceso.
- En **Actividad → Recuerdo → Memoria central**, busca en la familia por esfera y proyecto y abre cada resultado por su dirección.
- En **Actividad → Recuerdo**, la dirección conserva la búsqueda y sus filtros para recargarla o volver a ella. Guarda una búsqueda o intervalo como investigación con nombre, notas y evidencias fijadas. Ábrela desde la lista o su dirección directa para repetir la consulta y saltar a un resultado fijado.

## Cómo se ejecuta

Python 3.11+; se requiere Windows para la captura de escritorio y las integraciones del sistema.

Windows:

```powershell
git clone https://github.com/Luissalet/TalosHoard.git
cd TalosHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m talos_hoard   # http://127.0.0.1:5220
```

Linux y macOS:

```sh
git clone https://github.com/Luissalet/TalosHoard.git
cd TalosHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m talos_hoard   # http://127.0.0.1:5220
```

Abre `http://127.0.0.1:5220`. `Start.cmd` prepara el entorno si hace falta. El servidor nunca abre una ventana por su cuenta; el Hoard Hub lee `faustus-plugin.json` para el lanzamiento explícito y el acceso MCP.

| Variable | Para qué sirve |
| --- | --- |
| `TALOS_DATA_DIR`, `TALOS_PORT` / `--port` | Carpeta de datos central y puerto. |
| `TALOS_URL`, `TALOS_TOKEN_FILE` | Ajustes del puente MCP. |
| `TALOS_KNOWLEDGE_DIR`, `TALOS_KNOWLEDGE_TICK_S` | Carpeta de los ficheros de publicación en la memoria central y segundos entre pasadas de envío (60 por defecto, 5 como mínimo). |

Una instalación nueva guarda los datos en `data/<módulo>`. Para conservar el historial de las apps originales, con todos los módulos apagados ejecuta `scripts\adopt_data.py --parent "C:\ruta\a\Hoards"`: solo escribe `data/modules.json` y deja donde están las bases de datos, capturas, imágenes del portapapeles, grabaciones, ajustes, tokens e instantáneas de disco. Los datos de un módulo también pueden reubicarse en `data/native/<módulo>/data`, moviendo árboles completos. Desactivar un módulo nunca borra su historial; al activarlo, el motor nativo retoma sus ajustes de privacidad y retención guardados.

## Conexión con Faustus y la familia Hoard

- **Privacidad de Pantalla**. La consulta local `GET /screen/api/private` devuelve `"configured": false` hasta que se guarda una elección. Con `"configured": true`, `"private": true` indica modo privado y `"private": false` indica modo no privado. Para guardar la elección, envía `POST /screen/api/private` con `{"private": true}` o `{"private": false}`. Ambas peticiones funcionan con Pantalla apagada y usan la protección local de peticiones de Talos. Guardar la elección deja Pantalla apagada.
- **Materiales**: el manifiesto declara lo que Talos tiene, acepta y entrega (`x-family.materials`) y `GET /api/family/things`, `/api/family/things/preview` y `/api/family/material` lo sirven, también con un módulo apagado. Grabaciones, actas, copias fijadas, copias reunidas, capturas fijadas, el relato del día, investigaciones, incidencias y webs vigiladas se encuentran y se ven desde cualquier app. Una grabación sale como WAV, Ogg, Markdown, texto, SRT o CSV; un acta, como Markdown, documento, CSV, tareas o plazos.
- **MCP**: `GET /api/agent/tools` lista un centenar de herramientas y `POST /api/agent/call` usa el token de `data/mcp-token`. Las llamadas a un módulo apagado responden `module_disabled` y nunca lo activan. `python mcp_server.py` es el puente por stdio; su catálogo funciona sin un servidor en marcha y nunca lanza uno. Los módulos se controlan con `GET /api/modules`, `PUT /api/modules/{id}` (`{"enabled": true|false}`) y `POST /api/modules/stop-all`, o con las herramientas `talos_modules` y `talos_set_module`.
- **Grupos de herramientas**: pantalla (`screen_*`), recortes (`clip_*`, incluidos `clip_bundle`, `clip_compare`, `clip_selections`), actividad (`activity_*`, incluidos `activity_project_resume` y `activity_procedure_draft`), audio (`scribe_*`, incluidos `scribe_requirements`, `scribe_chapters`, `scribe_echo_check`, `scribe_bench`), servicios (`service*`, `sites_*`, incluidos `sites_seo`, `sites_seo_run`, `sites_seo_baseline`), disco y recuerdo. Todas las herramientas están listadas en [`provenance/`](provenance/).
- **Atención y granja de Faustus**: el módulo de Servicios lee qué espera Faustus de ti (`faustus_attention`) y qué está ejecutando (`faustus_farm`) con tokens de solo lectura. Sigue a Faustus allí donde viva: primero `CASSANDRA_FAUSTUS_URL` (por defecto `http://127.0.0.1:7000`) y después la dirección que publica el Hub cuando Faustus corre en una Spark. Los tokens solo se envían a este equipo o a una dirección de tu tailnet (`*.ts.net`, `100.64.0.0/10`).
- **Copiloto**: Talos sirve él mismo el panel de Faustus (`/api/copilot/*`, también bajo la ruta de cada módulo). La interfaz de Servicios informa al asistente del servicio, sitio, incidencia o filtro en pantalla; la conversación vive en Faustus.
- **Hub**: eventos y avisos, y entradas de compatibilidad para las identidades retiradas que mantienen funcionando los tokens, referencias y llamadas entre apps de la familia sin ejecutar los servidores antiguos. Los compromisos de las reuniones alimentan la app de personas, y las herramientas de audio también responden en `/legacy/funes/`.
- **Modelos**: las peticiones al modelo de texto usan el servicio de modelo global configurado en la familia; los motores de audio y visión conservan sus descargas locales opcionales de modelos y sus arrendamientos de GPU. Ningún modelo se carga mientras su módulo está apagado.
- **Skills**: `hoard-what-happened`, `hoard-daily-digest`, `systematic-debugging` y `local-voice-comparison` se ofrecen a los agentes que se conectan.
- **Memoria central (Mopple)**: de Talos solo sale conocimiento curado: los resúmenes de sesiones de trabajo y los procedimientos reutilizables que tú o un agente publicáis expresamente, y las actas de reunión ya finalizadas (resumen, decisiones y preguntas abiertas). Las transcripciones, el audio, las capturas, el portapapeles, los títulos de ventana y el resto de la actividad en bruto no salen nunca. El ajuste `knowledge.publish` (`PUT /api/knowledge/settings`, `{"publish": "off"|"file"|"push"}`) viene en `off` y entonces no se publica nada. Con `file`, lo publicado se escribe en `mopple-summaries.jsonl`, junto a los datos de actividad, que es lo que lee el importador de Mopple; con `push` además se envía en el momento con el cliente común de la familia (queda en cola local si Mopple no está) y también se envían las actas al quedar finalizadas. Se publica con las herramientas `summary_publish` (`text` curado con `start`/`end`, o un `day` con la narración de «Escribe mi día» guardada) y `procedure_publish` (`text` verificado, o el borrador de actividad de una ventana), se retira con `summary_unpublish` / `procedure_unpublish` y se consulta con `knowledge_status` o el bloque `knowledge` de `/api/health`. El importador solo añade: retirar una entrada en modo `file` no borra lo que Mopple ya importó. Publicar otra vez el mismo contenido no escribe ni envía nada; en modo `push`, lo que Mopple rechazó (por ejemplo, porque el Hub no aceptó el token) se vuelve a enviar en cada ciclo, y una retirada que Mopple no silenció se muestra como error y se reintenta al retirarla de nuevo. En modo `push`, retirar silencia el elemento en Mopple en la esfera y el proyecto en que se archivó (Mopple acepta el silencio porque Talos es la app dueña de la dirección), así que deja de salir en la búsqueda, en «Hoy» y en «Relacionado»; publicarlo de nuevo lo recupera.
- **Memoria central en la interfaz**: la página **Memoria central** (`/static/knowledge.html`, en la barra) elige el modo (desactivada, fichero, envío inmediato), dice qué no sale nunca, muestra los contadores de publicado / pendiente de envío / rechazado con el último error y lista lo publicado (tipo, título e id, fecha, estado de entrega) con **Retirar** tras una confirmación; las actas enviadas aparecen en la lista, pero se silencian en Mopple, no aquí. Los gestos están donde se ven las cosas: **Escribe mi día** (Actividad → Hoy) publica la narración del día (pide el proyecto) o la retira; el borrador de procedimiento de **Reuniones y procedimientos** publica su Markdown tal como se ve (título y proyecto opcional) o lo retira; el acta final de una reunión (página de la sesión en Audio y pestaña de reunión) indica si se envió, si espera en la cola, si se rechazó o si irá por el importador. Con la publicación desactivada, cada botón de publicar está deshabilitado y explica por qué. `GET /api/knowledge/minutes/{session_id}` responde ese estado por reunión (nunca el texto del acta) y `GET /api/knowledge` da a cada entrada su `status` (`file`, `sent`, `queued`, `refused`) y las `minutes` enviadas.
- **Relacionado en la familia**: en la página de una sesión de Audio con acta final, **Ficha** muestra lo que las otras aplicaciones de la familia saben de esa reunión, agrupado por aplicación y con cada entrada abriendo el sitio exacto en su aplicación; en **Reuniones y procedimientos**, un procedimiento publicado muestra lo mismo debajo de su estado. Del acta solo se lee lo que Talos publicaría de ella (resumen, decisiones y preguntas abiertas; nunca acciones, participantes ni transcripción) y de ahí solo salen el título y unas pocas palabras distintivas; un procedimiento solo envía su título y un borrador sin publicar no pregunta nada. El servidor decide el ámbito a partir del `uri` del elemento (`KnowledgePublisher.related_scope`): el acta, en la esfera y el proyecto de su sesión (personal y sin proyecto si la sesión no los fija), como la archiva Talos; un procedimiento o resumen publicado, en la esfera y el proyecto con que se publicó. El `scope` de la página no cuenta y los elementos del propio Talos no aparecen. Un acta sin terminar, que se está reescribiendo o de una sesión con la etiqueta `privado`, `privada` o `private` no pregunta nada (`data-private`), y el servidor también la rechaza (409 o 403). Rutas: `GET /api/family/related`, `GET /api/family/related/open`, `GET /api/family/related.js`.
- **Enlaces de la familia**: un `hoard://<app>/<tipo>/<id>` en el acta de una sesión de Audio o en un procedimiento propuesto se convierte en un enlace «app · título» que abre el sitio exacto en su aplicación; las URI de las notas de la sesión aparecen enlazadas debajo. Nunca en una sesión privada. Talos lo resuelve con su propio `/api/family/open` como `talos`. El panel de relacionados queda en silencio (rechazo explícito, sin «Reintentar») con actas privadas, sin terminar o sin publicar.
- **Esfera de una sesión en la memoria**: **Ficha**, en la página de una sesión, fija la esfera (personal, trabajo, autónomo) y un proyecto opcional donde se archiva su acta (`PATCH /audio/api/sessions/<id>` `{sphere, project}`; `""` quita el proyecto). Sin tocarlo no cambia nada: esfera personal y sin proyecto (la migración 6 añade las dos columnas con ese valor). La publicación inmediata, «Relacionado en la familia» y el estado del acta lo usan. El importador de Mopple archiva las actas que lee de la base de audio con esa misma esfera y proyecto, así que el importador y el envío inmediato acaban en el mismo sitio.

## Estructura del proyecto

| Ruta | Contenido |
| --- | --- |
| `talos_hoard/` | Servidor combinado, ciclo de vida de los módulos y catálogo de herramientas |
| `argus/`, `cassandra_hoard/`, `diskhoard/`, `echo/`, `funes_hoard/` | Motores de los módulos Pantalla, Servicios, Disco, Portapapeles y Audio/Actividad |
| `ui/` | Proyectos de interfaz nativa (`npm ci && npm run build` en cada uno; los recursos compilados están incluidos); [DESIGN.md](DESIGN.md) dice cómo se ven |
| `compatibility/` | Manifiestos que conservan las identidades retiradas |
| `provenance/` | Licencias y commits de origen exactos |
| `scripts/` | Adopción de datos, generador del catálogo, servidor de QA sintético, verificación MCP |
| `tests/`, `legacy_tests/` | Suites de pruebas |

```powershell
python -m pytest tests -q      # necesita pytest y pytest-asyncio
```

`scripts/qa_server.py` arranca una instancia sintética con captura y audio simulados y motores de red sin conexión.

Licencia: MIT (véase `LICENSE`).
