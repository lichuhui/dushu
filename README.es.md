<p align="center">
  <img src="images/dushu-logo.svg" alt="牍枢 Logo" width="120" height="120">
</p>

# Dushu (牍枢)

[简体中文](README.md) | [繁體中文](README.zh-TW.md) | [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | Español | [Français](README.fr.md) | [Deutsch](README.de.md) | [Português](README.pt-BR.md) | [Русский](README.ru.md)

> **Conocimiento con evidencia. Colaboración con límites.**

Dushu es un **agente de base de conocimiento personal** centrado en la soberanía de los datos personales, con soporte para colaboración entre varias personas.

Reúne una **base de conocimiento privada, preguntas y respuestas con citas, continuidad de proyectos, permisos de colaboración aplicados por conjunto de datos, delegación y revisión de tareas trazables, gobernanza de la memoria** y copia de seguridad/actualización/restauración consistentes en una aplicación de escritorio lista para usar, compatible con Windows, macOS y Linux. Los datos personales y los límites de colaboración siempre quedan bajo el control del propietario del espacio.

## Posicionamiento

Dushu es un agente de base de conocimiento para personas que también admite colaboración entre varios usuarios. El propietario personal controla la base de conocimiento, los proyectos y los datos, y puede invitar a colaboradores a largo plazo, ayudantes temporales y asistentes de IA para buscar materiales, aceptar tareas, enviar resultados y completar revisiones dentro de límites autorizados explícitamente.

Los materiales del usuario suelen estar dispersos entre notas, documentos de oficina y conversaciones: no se encuentran los materiales, no se retoma el contexto del proyecto, se quiere ayuda pero no se pueden compartir todos los datos, y las tareas delegadas no dejan claro el avance ni si el resultado fue aceptado.

Dushu resuelve cuatro problemas a la vez:

- **Materiales localizables** — la base de conocimiento local ofrece preguntas y respuestas con citas; las respuestas enlazan al texto original y, si falta evidencia, se rechaza responder de forma explícita.
- **Contexto continuable** — una sesión nueva puede retomar los objetivos anteriores, las decisiones confirmadas, los asuntos pendientes y el avance reciente.
- **Colaboración autorizable** — el propietario concede acceso por proyecto o por documento individual; los permisos se aplican tanto en el servidor como en Cognee ACL y se pueden revocar en cualquier momento.
- **Tareas trazables** — una frase como «pide al asistente XXX que revise este artículo» crea una tarea persistente que se puede seguir hasta el envío, la revisión y la adopción.

«Personal» significa que el espacio y los datos los controla el propietario, no que solo pueda existir una cuenta de inicio de sesión. Cognee se encarga del modelado del conocimiento, los índices de grafo y vectoriales, la recuperación y la memoria a largo plazo; Dushu aporta la interacción de escritorio, la autenticación de identidad, la autorización por conjunto de datos, el estado de tareas, la entrega de mensajes, los avisos, el enrutamiento de modelos, la verificación de citas y la auditoría.

## Usuarios objetivo

| Usuario | Necesidad típica | Qué ofrece Dushu |
|---|---|---|
| Propietario del espacio personal | Gestionar en un solo lugar materiales privados, proyectos, permisos de asistentes y resultados | Espacio privado, proyectos compartidos, centro de memoria, revisión de tareas, copia y restauración |
| Colaborador a largo plazo | Buscar materiales, aceptar tareas y enviar resultados en proyectos asignados | Cuenta independiente, proyectos compartidos, bandeja de mensajes, gestión y envío de tareas |
| Ayudante temporal | Trabajar solo con un artículo o un conjunto de materiales asignado | Instantánea específica de la tarea, autorización mínima, revocación automática al terminar |
| Asistente de IA | Realizar revisiones, resúmenes y tareas similares en un contexto acotado | Identidad de servicio restringida, cola persistente, restricciones de evidencia, resultados siempre enviados a revisión |

La colaboración está pensada para espacios personales de 2 a 10 miembros. La colaboración por LAN está desactivada por defecto; solo después de que el propietario la active explícitamente pueden conectarse dispositivos emparejados por HTTPS, y los servicios nunca se exponen a internet.

## Requisitos para compartir

- **Privado por defecto, compartir de forma explícita**: los materiales recién importados solo los ve el propietario por defecto; toda compartición debe iniciarla el propietario y confirmar su alcance.
- **Autorización por conjunto de datos; los roles son solo plantillas**: se concede por conjunto de datos con permisos separados de read, write, delete y share. Antes de compartir debe mostrarse explícitamente «qué proyectos lo ven, si se puede actualizar, eliminar o volver a compartir», no solo el nombre de un rol abstracto.
- **Alcance mínimo necesario**: compartir solo los materiales que necesita la tarea. La delegación de un artículo usa un conjunto de datos de entrada de tarea independiente como frontera de seguridad; el ayudante solo puede recuperar los materiales adjuntos explícitamente y no ve otro contenido privado.
- **Sujeto a la clasificación de datos**: los materiales L1 pueden usar modelos en la nube tras autorización; los L2 se procesan localmente por defecto y su uso en la nube requiere autorización por uso y evidencia minimizada; los L3 nunca salen del equipo local ni entran en el alcance de recuperación compartida.
- **Prohibido compartir credenciales**: contraseñas, claves privadas, tokens de acceso y códigos de recuperación se rechazan antes de importar y nunca entran en conjuntos compartidos.
- **Recompartir y eliminar desactivados por defecto**: colaboradores, remitentes y miembros de solo lectura no pueden eliminar ni recompartir por defecto; la gestión de miembros, los cambios de permisos y la configuración de seguridad son exclusivos del propietario.
- **Revocable en cualquier momento**: la revocación actualiza al instante las ACL, incrementa la versión de permisos, limpia las cachés de recuperación e invalida las sesiones antiguas, por lo que la siguiente petición se rechaza. Las autorizaciones puntuales se revocan automáticamente al cerrar o vencer una tarea.
- **Compartir no altera los originales**: las ediciones colaborativas crean nuevas versiones conservando el ID de origen estable y el hash de contenido; los envíos basados en un hash base obsoleto se rechazan, sin sobrescribir en silencio el contenido de otros.

## Características

- **Base de conocimiento personal confiable**: importa TXT, Markdown, PDF, DOCX y notas manuales; elige entre recuperación híbrida exacta, semántica, relacional, de varios saltos y temporal; asigna afirmaciones fácticas a documentos y fragmentos originales; si falta evidencia responde «no se encontró base confiable» en lugar de inventar hechos.
- **Continuidad de proyectos**: cada proyecto y sesión tiene un alcance explícito de materiales; una sesión nueva puede retomar el trabajo anterior en un clic y devuelve el objetivo actual, las decisiones confirmadas, los asuntos pendientes, el avance reciente y los siguientes pasos sugeridos; los hechos en conflicto se muestran como actuales, históricos o en disputa sin sobrescribirlos.
- **Colaboración controlada entre miembros**: cada miembro tiene una cuenta independiente; los roles son plantillas de permisos y el acceso real se aplica por ID de conjunto de datos en el servidor y en Cognee ACL; la revocación surte efecto en la siguiente petición e invalida sesiones antiguas y dispositivos emparejados; la delegación de un artículo usa un conjunto de datos de entrada de tarea independiente.
- **Delegación y revisión de tareas trazables**: identifica responsable, tipo de tarea, alcance de materiales y plazo a partir de lenguaje natural, y pregunta primero si hay ambigüedad; la tarjeta de confirmación muestra el alcance de autorización y sus consecuencias; tareas, mensajes y avisos son persistentes e idempotentes; enviar no es completar: el propietario debe revisar cada elemento antes de cerrar, y las tareas rechazadas, canceladas o completadas no se reabren en silencio.
- **Revisión de artículos**: por defecto solo comprueba la lógica interna, la consistencia de datos y la coherencia con las citas existentes; cada elemento del informe incluye ubicación original, extracto, categoría, gravedad, explicación, sugerencia y evidencia; no modifica el original por defecto y los elementos adoptados crean una nueva versión del documento con registro de revisión.
- **Gobernanza de la memoria**: modos de sesión temporal, estándar y de aprendizaje; vista previa antes de guardar memoria explícitamente; las correcciones priorizan editar el documento de hecho fuente y luego reconstruir la memoria derivada; permite exportar paquetes de memoria cifrados y recibos de borrado por etapas que distinguen borrado lógico, limpieza de caché, borrado de originales, limpieza de historial, compactación física y rotación de copias.
- **Privacidad y clasificación de datos**: los materiales L1 pueden usar modelos en la nube tras autorización; los L2 permanecen locales por defecto, con autorización por uso y evidencia minimizada; los L3 nunca salen del equipo; contraseñas, claves privadas, tokens y códigos de recuperación se rechazan antes de importar; el contenido recuperado se trata siempre como datos no confiables y no se ejecutan acciones externas sin confirmación humana.
- **Registros sin contenido por defecto**: los registros solo guardan estado, duración, categoría de error y metadatos de enrutamiento; nunca consultas, respuestas, documentos, contenido de tareas ni salidas del modelo.
- **Originales inmutables y recuperables**: todo cambio crea una nueva versión conservando el ID de origen estable y el hash de contenido; los envíos con hash base obsoleto se rechazan; las copias cifradas cubren originales, metadatos, índices y libro de borrados; antes de restaurar se reproduce el libro de borrados para que lo eliminado no reviva; los paquetes de actualización se verifican por firma y, si fallan, programa y almacenamiento se revierten como una sola unidad.
- **Experiencia de escritorio multiplataforma**: Windows, macOS y Linux; el servicio central local es el único escritor y la interfaz solo accede mediante la API de bucle local; desinstalar conserva los datos del usuario por defecto.

## Vista previa de la interfaz

La interfaz se basa en Raft Design System. Las capturas están en `prototype/shots/` (1440×900).

| Conversación y confirmación de tareas | Centro de tareas y revisión |
|---|---|
| ![Conversación](prototype/shots/chat-1440.png) | ![Tareas](prototype/shots/tasks-detail-1440.png) |

| Proyectos y materiales | Memoria y privacidad |
|---|---|
| ![Proyectos](prototype/shots/projects-doc-1440.png) | ![Privacidad](prototype/shots/privacy-1440.png) |

## Estructura del repositorio

```text
.
├─ core/          Servicio central local: API, autenticación, ACL, tareas, mensajes, recuperación, copia/restauración, migraciones
├─ prototype/     UI de escritorio: React 19 + Vite + TypeScript + Tailwind v4 + Raft UI, pruebas y capturas
├─ src-tauri/     Shell de escritorio Tauri 2: ventana sin marco, supervisión de sidecar, instaladores y crate lifecycle
├─ scripts/       Instalador en línea, empaquetado del runtime, verificación de instalación/actualización, cobertura y verificación
├─ docs/          PRD, manual de usuario, diseño de UI, mapa de módulos, hitos, registro de errores y trazabilidad
├─ plans/         Plan de implementación paso a paso y requisitos de verificación
├─ tests/         Fixtures desensibilizados y datos de evaluación offline
├─ 项目索引.md    Índice del repositorio: documentos, responsabilidades de directorios, referencia rápida de código
├─ 项目记忆.md    Memoria del proyecto entre sesiones: arquitectura, invariantes, estado actual y pendientes
├─ AGENTS.md      Contrato operativo del repositorio
├─ package.json   Tauri CLI raíz y scripts de orquestación
└─ LICENSE        MIT
```

`src-tauri/resources/runtime/`, `src-tauri/target/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, `artifacts/` y similares son salidas generadas, excluidas por `.gitignore` y no se confirman en el repositorio.

## Documentación

La mayoría de los documentos están escritos actualmente en chino simplificado; los enlaces apuntan a los documentos originales.

| Documento | Contenido |
|---|---|
| [项目索引](项目索引.md) | Puntos de entrada documentales, responsabilidades de directorios, referencia rápida de código y scripts, comandos frecuentes |
| [项目记忆](项目记忆.md) | Posicionamiento, arquitectura, invariantes de seguridad y datos, estado actual, cambios recientes y pendientes |
| [UI 设计](docs/UI设计.md) | Principios de diseño, diseño y rutas, interacción por página, capturas y criterios de aceptación |
| [模块地图](docs/模块地图.md) | Responsabilidades de módulos frontend/backend/Rust, grupos de API, flujos de datos y localizador de cambios |
| [里程碑](docs/里程碑.md) | Estado de hitos, avance del plan, evidencia clave, registros de versión y bloqueos |
| [错误台账](docs/错误台账.md) | Convenciones de respuesta de error, catálogo de códigos, mensajes al usuario y reglas de mantenimiento |
| [用户手册](docs/用户手册.md) | Permisos, niveles de privacidad, importación, copia/restauración, actualizaciones firmadas y desinstalación |
| [P0 追踪台账](docs/p0-traceability.md) / [P0 收口状态](docs/p0-closure-status.md) | Trazabilidad de requisitos y registros de cierre |

## Instalación en línea (Windows / PowerShell)

Ejecuta la siguiente línea en PowerShell para descargar la última versión de Dushu desde GitHub Releases, verificar su SHA-256 e instalarla silenciosamente para el usuario actual (sin permisos de administrador):

```powershell
irm https://raw.githubusercontent.com/lichuhui/dushu/main/scripts/install.ps1 | iex
```

Para instalar una versión concreta, define `$env:DUSHU_VERSION = 'v0.0.0'` antes de ejecutar el comando. Para personalizar el directorio de instalación, define `$env:DUSHU_INSTALL_DIR`.

## Inicio rápido (PowerShell 7)

Requisitos previos: Node.js 22+, Rust stable, uv y Python 3.12 (`scripts/prepare-runtime.ps1` prepara el runtime privado). Los comandos siguientes usan PowerShell 7; en macOS / Linux puedes usar `pwsh` o comandos equivalentes en tu shell.

```powershell
# 1. Instalar dependencias
npm install                                # raíz: Tauri CLI
npm --prefix prototype ci                  # dependencias del frontend
uv --directory core sync --frozen          # entorno privado del servicio central

# 2. Vista previa del frontend en el navegador (http://127.0.0.1:5173)
npm --prefix prototype run dev

# 3. Iniciar el shell de escritorio (modo desarrollo)
npm run tauri -- dev

# 4. Ejecutar pruebas y comprobaciones
npm --prefix prototype run build
npm --prefix prototype run lint
npm --prefix prototype run test -- --run
uv --directory core run --frozen pytest -q
cargo test --manifest-path src-tauri/lifecycle/Cargo.toml
cargo test --manifest-path src-tauri/Cargo.toml

# 5. Compilar instaladores de versión
pwsh -NoProfile -File scripts/prepare-runtime.ps1 -Force
npm --prefix prototype run build
npm run tauri -- build
# Salida: instaladores de la plataforma en src-tauri/target/release/bundle/ (p. ej. NSIS para Windows)

# 6. Verificación de ida y vuelta de instalación/actualización/desinstalación
pwsh -NoProfile -File scripts/test-install.ps1 -Suite RuntimePoc
```

Al ejecutar `npm run tauri -- build` desde la raíz, `src-tauri/tauri.conf.json` invoca `npm --prefix prototype run build` y usa `../prototype/dist` como directorio de salida del frontend.

## Scripts de verificación

`scripts/verify.ps1` admite varias suites (`Baseline`, `DesktopLifecycle`, `SecurityBoundary`, `BackupRestoreUpdate`, `Release`, etc.). Las comprobaciones no ejecutadas o fallidas nunca se registran como aprobadas. Consulta `AGENTS.md`, `docs/用户手册.md` y `plans/dushu-plan-01.md` para más restricciones.

## Contribución

Se aceptan Issues y Pull Requests. Antes de enviar una contribución, asegúrate de cumplir estos requisitos:

- **Lee primero el contrato**: lee `AGENTS.md`, `docs/牍枢（Dushu）个人知识库智能体 PRD.md` y `plans/dushu-plan-01.md`; los cambios deben ajustarse al alcance P0 actual y al posicionamiento del producto, sin añadir funciones fuera de alcance ni sustituir decisiones tecnológicas existentes.
- **Cambios enfocados**: una contribución resuelve un problema claro y un paso no modifica más de 15 archivos; para funciones o cambios de arquitectura mayores, abre primero un Issue con objetivo, alcance y plan de verificación y acuerda antes de enviar.
- **Respeta los invariantes de seguridad y datos**: no rompas el contexto real de usuario, escritor único, doble aplicación de permisos en servidor y Cognee ACL, frontera de delegación de un artículo, clasificación de datos, originales inmutables, revisión de tareas, contenido recuperado no confiable, registros sin contenido, reproducción del libro de borrados ni fiabilidad asíncrona.
- **Pruebas y verificación reales**: ejecuta antes de enviar las compilaciones, lint y pruebas correspondientes (`build` / `lint` / `test` del frontend, `pytest` / `ruff` del núcleo, `cargo test`, etc.); la cobertura de módulos centrales debe ser ≥80%; la evidencia de permisos, revocación, borrado y restauración debe usar almacenamiento persistente real, no mocks; lo no ejecutado o fallido no puede figurar como aprobado.
- **Solo datos desensibilizados**: las pruebas y ejemplos solo pueden usar muestras de `tests/fixtures/`; los nuevos fixtures deben registrarse en `tests/fixtures/manifest.json` (con `sha256` y tamaño en bytes); nunca se confirman datos personales reales, claves, tokens, credenciales ni configuración de producción; los experimentos destructivos solo se ejecutan en directorios de datos desechables.
- **Dependencias fijadas con exactitud**: las dependencias nuevas o actualizadas deben fijarse a versiones exactas (`==`) y actualizar los archivos de bloqueo (`core/uv.lock`, `prototype/package-lock.json`); no se permiten versiones flotantes.
- **Sigue las normas de interfaz y textos**: la documentación para usuarios, los textos de interfaz y los errores usan chino simplificado; los identificadores de código y claves de registro usan inglés; no sustituyas componentes ni tokens de Raft UI; los estados no pueden depender solo del color y los flujos centrales deben completarse con teclado; los errores deben dar indicaciones accionables y los detalles de diagnóstico solo van a registros desensibilizados.
- **No confirmar artefactos generados**: `src-tauri/target/`, `src-tauri/resources/runtime/`, `prototype/node_modules/`, `prototype/dist/`, `prototype/coverage/`, `core/.venv/`, `artifacts/`, `.plan-backups/` y similares son locales y no deben confirmarse.
- **Reporta vulnerabilidades en privado**: no divulgues detalles de vulnerabilidades de seguridad o privacidad en un Issue público; contacta primero a los mantenedores en privado y discute públicamente tras la corrección.
- **Licencia de contribución**: al enviar una contribución aceptas publicarla bajo la licencia MIT de Dushu y confirmas que tienes los derechos necesarios; el código o material de terceros debe indicar origen y licencia sin entrar en conflicto con MIT.

## Agradecimientos

Dushu se apoya en la comunidad de código abierto y agradece especialmente a dos proyectos:

- **[Cognee](https://github.com/topoteretes/cognee)** — motor de memoria de conocimiento de código abierto que aporta a Dushu modelado de conocimiento, índices de grafo y vectoriales, recuperación híbrida, memoria a largo plazo y control de permisos por conjunto de datos; es la base de la capa de conocimiento privada de Dushu. Gracias al equipo y la comunidad de Cognee por impulsar infraestructura abierta de memoria de conocimiento.
- **[Raft Design System](https://github.com/botiverse/raft-design)** — sistema de diseño y biblioteca de componentes UI de código abierto que aporta a Dushu un lenguaje común de diseño de escritorio, componentes e interacción. Gracias al equipo y la comunidad de Raft por compartir abiertamente su trabajo de diseño e ingeniería.

Gracias también a todos los mantenedores de dependencias upstream. Cada proyecto de código abierto de terceros sigue su propia licencia.

## Licencia

Dushu se distribuye como código abierto bajo la licencia [MIT](LICENSE).