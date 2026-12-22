# Talos's Hoard: ficha para Faustus

## Una barra para todos los módulos

Todas las páginas llevan la misma barra (`talos_hoard/frame.py`, `web/frame.css`, `web/frame.js`): los módulos como pestañas, Ctrl K, Reuniones y procedimientos, Memoria central, Funciones, tema e idioma. El tema y el idioma se eligen una vez para todo Talos (`talos-theme`, `talos-lang`). Cómo se ve cada cosa está en `DESIGN.md`.

## La reunión sobre su reloj

- Página de una sesión (`/audio/#/sesiones/<id>`, con `?t=<segundo>` o `?accion=<acuerdo>`): carriles por voz, capítulos, pantalla, copias y archivos; texto por turnos; acta y ficha al lado.
- `meeting_moments {session_id, at?, seconds?}` dice qué ventana había delante, qué se copió y qué archivos se abrieron, en segundos desde el principio. Rutas: `GET /api/meetings/<id>/moments` y `GET /api/meetings/<id>/screen/<captura>?small=1`. Lee las bases de Pantalla, Portapapeles y Actividad sin encender esos módulos; nunca devuelve copias sensibles ni capturas de fuera de la reunión, y una grabación importada no tiene momentos porque su reloj no es el de este equipo.
- Texto: `scribe_correct`, `scribe_speaker`, `scribe_import_transcript`; por HTTP, `PATCH /audio/api/sessions/<id>/segments`, `POST …/segments/restore`, `POST …/speakers`, `POST /audio/api/import/transcript`.
- Voces: `scribe_voices {session_id, separate?, again?, not_person?, undo?, wait_s?}` separa a quienes hablan en «otros» (o en una pista única) con el motor de Boltagon (`FUNES_VOICE_URL`, o la dirección que tenga en el Hub). Cada voz queda como «Voz N» y trae `maybe {name, uri, confidence}` si se parece a alguien conocido: se pregunta, no se escribe. `scribe_speaker` le pone nombre y Boltagon la recuerda. Al acabar una reunión se hace solo, antes del acta (`separate_voices` en los ajustes). Por HTTP, `GET|POST /audio/api/sessions/<id>/voices`, `POST …/voices/refuse` y `POST …/voices/undo`.
- Acta: `minutes_edit`; por HTTP, `PATCH /audio/api/sessions/<id>/minutes` con `summary`, `decisions`, `open_questions`, `participants` o `actions`. `POST …/minutes {regenerate, propose}` vuelve a escribirla y deja las diferencias como propuesta.
- Propuestas: `recording` (`title`, `notes`, `tags`, `voices/<línea>/name`, `lines/<id>/text|speaker`) y `minutes` (`summary`, `decisions/<id>`, `questions/<id>`, `actions/<id>/action|owner|counterpart|due`, `participants`). Una voz se nombra por la primera línea que dice.

## Direcciones de cada cosa

`x-family.open`: grabación y acta en Audio, copia (`/clipboard/#/historial/<id>`), selección (`/clipboard/#/historial?reunidas=<id>`), captura (`/screen/#/linea/<id>`), día (`/activity/#/today/<día>`), investigación (`/activity/#/timeline/<id>`), incidencia (`/services/#/incidents/<id>`) y web (`/services/#/sites/<id>`).

## Voz a texto y requisitos
- Voz a texto de respaldo en CPU (`transcribe_engines`, `transcribe_file` con `engine`; ajustes «Motor» y «Whistle para audios cortos»).
- Reuniones a requisitos y pendientes (`scribe_requirements`, `scribe_requirement_link`; REST bajo `/audio/api/sessions/{id}/requirements`).
- Observación de pantalla a borrador de procedimiento (`activity_procedure_draft`; REST `POST /activity/api/procedure/draft`).
- Página `/static/analysis.html` (castellano e inglés) con ambas vistas.
- `faustus_attention` y `faustus_farm` (y la tarjeta de la granja del panel) siguen a Faustus cuando corre en una Spark: prueban `CASSANDRA_FAUSTUS_URL` y luego la dirección que publica el Hub, y aceptan direcciones de la tailnet (`*.ts.net`, `100.64.0.0/10`) además de loopback. El resultado trae `url` (la que contestó) y, si ninguna contesta, `tried`.
- En Disco, la carpeta actual y el espacio libre de la barra de rutas seleccionan la ruta completa para copiarla con `Ctrl+C`.

La portada **Funciones** enlaza las investigaciones y sesiones recientes de los módulos activos. Usa las listas de la API de Actividad y Audio para abrir el elemento directamente.

## Voz a texto de respaldo
- Dos motores: faster-whisper (el preciso, GPU cuando la hay) y Whistle, un modelo de unos 17 MB que reconoce español, inglés, alemán, francés, italiano, neerlandés y polaco en CPU en décimas de segundo por audio corto.
- En Ajustes, «Motor» elige `auto`, `whisper` o `whistle`; `auto` usa faster-whisper y pasa a Whistle cuando no puede cargarse. «Whistle para audios cortos» fija los segundos por debajo de los cuales se transcribe con Whistle primero (0 = solo como respaldo).
- `transcribe_file` acepta `engine` por trabajo y devuelve `engine` junto al texto, los segmentos y las palabras con sus tiempos; `transcribe_engines` dice qué motores hay, sus idiomas y qué hace `auto`.
- El motor elegido se aplica también a las grabaciones e importaciones de sesiones, no solo a la API.
- El modelo se descarga una vez y se guarda en la caché del paquete; `FUNES_WHISTLE_WEIGHTS` apunta a un fichero ya descargado. El contador anónimo del paquete queda desactivado salvo que se ponga `CACTUS_TELEMETRY`.
- Se instala aparte: `pip install cactus-compute` (o el extra `whistle`). Sin él, todo sigue funcionando con faster-whisper.

## Reuniones
- Reglas lingüísticas deterministas, sin modelo, en castellano e inglés: compromiso firme, propuesta, pregunta abierta (con quién debe responder), decisión y requisito.
- Cada elemento da el indicio exacto (`cue`, `cue_rule`), la confianza y el fragmento de origen con reproducción (inicio, fin, texto).
- «Podríamos», «could», «maybe we», condicionales y decisiones negadas o pendientes nunca son compromisos firmes.
- Los requisitos y decisiones se vinculan a un entregable o decisión con una referencia externa libre (no hay CRM).
- Exporta Markdown, JSON y `commitments` (formato `talos.commitment/1`, que People importa con `commitments_import_talos`).

En **Reuniones y procedimientos**, «Enviar compromisos a People» llama a la importación de compromisos a través del Hub. Faustus lo ejecuta con `scribe_commitments_send`. La API ofrece `POST /audio/api/sessions/<id>/requirements/transfer`. El resultado da recuentos de importados, pendientes de revisión, duplicados y rechazados, con las direcciones de los nuevos compromisos. People deduplica por referencia de origen al reintentar.

**Seguimiento de reuniones** reúne las acciones y preguntas de las actas finales, ordena los pendientes por vencimiento y abre el fragmento de evidencia o la sesión. Faustus puede filtrar por proyecto y estado con `scribe_follow_up` y resolver o reabrir un pendiente con `scribe_follow_up_set`. La página es `/static/follow-up.html` y las rutas de Audio son `GET /audio/api/sessions/follow-ups/items` y `PUT /audio/api/sessions/follow-ups/<sesión>/<pendiente>`.

## Procedimiento desde pantalla
- Pasos: cambios de aplicación, formularios, copiar y pegar, clics, archivos, cada uno con su evidencia (eventos y captura más cercana).
- Entradas con nombre; los valores que parecen secretos se enmascaran en toda la salida.
- Incógnitas explícitas: intención no visible, estados no observados, clics sin elemento, huecos, pegados no vistos.
- Es solo un borrador: no ejecuta nada en el ordenador observado.

## Incidencias de las Sparks

Las de tipo `house` las cuenta Prometheus: qué se cayó o se colgó en una Spark, qué se hizo y si hace falta alguien. Salen en `svc_incidents` y `svc_why_down` como las demás, también las de los días con el PC apagado. Para actuar, `house_status` y `house_act` de Prometheus.

## Cronología de incidencias

En Servicios → Incidencias, el detalle ordena las pruebas disponibles por hora. La cronología aparece en `GET /services/api/incidents/<id>` y en el campo `timeline` de `svc_why_down`. Las entradas sin hora se mantienen al final.

## Comparar escaneos de disco

Desde Disco → Comparar escaneos se guarda una referencia por carpeta raíz. Los escaneos posteriores de la misma raíz muestran el cambio total, las variaciones de las carpetas de primer nivel y los tamaños por extensión. Desde la comparación se abre una carpeta que aún exista en el escaneo.

Faustus puede guardar la referencia con `disk_save_scan_reference` y leer el cambio con `disk_compare_scans`. HTTP ofrece `POST /disk/api/scan/comparison/reference` y `GET /disk/api/scan/comparison`.

## Buscar en la memoria central

En Actividad → Recuerdo → Memoria central se envía la consulta escrita, con su esfera y proyecto elegidos. Talos muestra resultados enlazados, estado vacío y reintento. Faustus puede hacer la misma consulta con `recall_family_search` o con `POST /activity/api/recall/family`.

## Investigaciones de Recuerdo

La dirección de Recuerdo conserva la consulta y sus filtros al recargar o volver atrás. En Actividad → Recuerdo se guarda una consulta o intervalo con un nombre, notas y referencias de evidencia. Al abrir la investigación por su dirección, Talos repite la búsqueda con el intervalo guardado. Las evidencias fuera de los resultados aparecen con su cita.

Faustus puede listar, guardar y quitar investigaciones con `recall_cases`, `recall_case_save` y `recall_case_delete`. `recall_case_save` acepta el identificador de una investigación para editarla. La dirección directa usa `/activity/#/timeline/<id>`. La interfaz usa `GET` y `POST /activity/api/recall/cases` y `DELETE /activity/api/recall/cases/<id>`.

## Relacionado en la familia
- En la página de una sesión de Audio con acta final, **Ficha** muestra lo que las otras aplicaciones de la familia saben de esa reunión, agrupado por aplicación y con enlace al sitio exacto. En **Reuniones y procedimientos**, un procedimiento ya publicado muestra lo mismo debajo de su estado.
- Del acta solo se lee lo que Talos publicaría de ella (resumen, decisiones y preguntas abiertas; nunca acciones, participantes ni transcripción) y de ahí solo salen el título y unas pocas palabras distintivas. Del procedimiento solo sale su título; un borrador sin publicar no pregunta nada.
- El ámbito lo decide el servidor a partir del `uri` (`KnowledgePublisher.related_scope`): un acta, la esfera personal, como la archiva Talos; un procedimiento o resumen publicado, la esfera y el proyecto con que se publicó. El `scope` que mande la página no cuenta y los elementos del propio Talos no aparecen.
- Un acta sin terminar, que se está reescribiendo o de una sesión con la etiqueta `privado`, `privada` o `private` no pregunta nada (`data-private`), y el servidor también la rechaza (409 o 403).
- Rutas: `GET /api/family/related`, `GET /api/family/related/open` y `GET /api/family/related.js`, montadas en `talos_hoard/runtime.py` con el paquete común de la familia hablando como `talos`.

## Límites
- Talos no registra clics ni pulsaciones; con el registro propio del módulo solo hay ventanas, portapapeles, capturas y archivos. Un registro de eventos aportado puede traer más.
- Las reglas son heurísticas: pueden fallar con frases largas, ironía o transcripciones con errores; por eso se muestra el indicio.
- Si se regenera la transcripción, los identificadores de elemento pueden cambiar y los vínculos quedan huérfanos (se listan como tales).
- Las vistas de requisitos y procedimientos están en `/static/analysis.html`. La interfaz de audio en React se reconstruye con `npx vite build` en `ui/funes_hoard/audio_ui`; el paquete generado se versiona en `funes_hoard/audio_memory/static`.

## Pruebas
- `python3 -m pytest -q tests` (incluye `tests/test_meeting_requirements.py`) y `legacy_tests/funes_hoard`.

## Pendientes
- Ninguno abierto.

## Skills for the agents that connect

This app carries procedures from the skill library of the family's workspace for the agents that connect to it: `hoard-what-happened`, `hoard-daily-digest`, `systematic-debugging`, `local-voice-comparison`. They are named in what an agent reads on connecting, read with `skills_list` and `skill_read`, searched and assigned with `skills_library` and `skills_assign`, and offered as prompts. The person chooses them on the skills page (`/api/agent/skills/page`) or in the hub's Skills tab; the `skills` block of `faustus-plugin.json` holds what the app asks for by default.

## App Dock

El servidor fusionado se puede enmarcar dentro del App Dock de Faustus: una navegación enmarcada (`iframe`/`frame`, solo GET) pasa la guarda cuando la página que la abre es un origen de Faustus conocido (el configurado o el que el Hub publica en su colocación). Los orígenes ajenos y los marcos `embed`/`object` se siguen rechazando. Lo cubre `tests/test_modules.py::test_dock_frames_from_a_known_faustus_origin_only`.

## Abrir por URI

`faustus-plugin.json` → `x-family.open` : `digest/meeting-<sesión>` → `/audio/#/sesiones/<sesión>` (el módulo de audio cuelga de `/audio/`; si está apagado, esa página lo dice); `digest/session-<id>` → `/static/knowledge.html?entry=project_session:<id>` y `procedure/procedure-<id>` → `/static/knowledge.html?entry=procedure:<id>` (`knowledge.js` marca esa entrada en «Lo publicado»; el texto sigue sin mostrarse). Las URI de origen (`audio-session`, `work-session`, `procedure-draft`) no abren nada concreto. Pruebas: `tests/test_open_uri.py` (usa el resolvedor real del Hub si su repo está al lado).

## Enlaces de la familia y esfera de las actas

- `knowledge.client.open_links().install_fastapi(app)` (paquete privado, habla como `talos`): `/api/family/open`, `/describe`, `/api/family/uri-links.js`. Enlazado en el acta y las notas de una sesión (no privada) y en `#procedure` de la página de análisis.
- Relacionado: `private`, `not_final` y `not_published` se rechazan con `fam_related.Declined` (HTTP 200, `declined`); el elemento usa `item-title` y `private-label`, sin remontar.
- Sesiones: columnas `sphere` (`personal` por defecto) y `project` (`''`), migración 6; `PATCH /audio/api/sessions/<id> {sphere, project}`; `sync_minutes`, `related_scope` y `minutes_state` (campo `scope`) las leen. El importador de Mopple (`mopple_hoard/migrate/talos.py`, `_minutes`) archiva también cada acta con la esfera y el proyecto de su sesión, así que `minutes_state` ya no avisa (se quitó `reason: importer_files_personal`, y también la rama que lo pintaba en `Minutes.jsx`; la interfaz de Audio está recompilada sin ella).

## Salud de las identidades absorbidas

El catálogo HTTP de cada identidad ofrece una sonda sin argumentos: `cassandra_link_health`, `argus_link_health`, `echo_link_health`, `funes_link_health` y `diskhoard_link_health`. Devuelven la identidad y si sus módulos están activos mediante el proxy HTTP del Hub o el puente MCP de compatibilidad. Son lecturas de la pasarela local y funcionan con los módulos apagados. Las herramientas nativas conservan sus requisitos de token. Si el servidor está parado, el comprobador del Hub informa «parado» sin enviar peticiones.

The same probes report the compatibility identity and which modules are enabled. They neither dispatch native tools nor inspect their data.
