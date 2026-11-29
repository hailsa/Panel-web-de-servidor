# Gestión de versiones

SHC utiliza versionado semántico y tags anotados de Git.

- `v0.1.0`: primera versión operativa del dashboard.
- `v0.2.0`: navegación, inventario de usuarios y estado detallado del servidor.
- `v0.3.0`: gráficos, Top 5 de procesos, iconografía SVG y reorganización visual.
- `v0.4.0`: energía segura, notificaciones operativas, navegación adaptable y corrección del uptime.
- `v0.4.5`: página de acceso, sesiones locales, consola integrada y reparación de las acciones de energía.
- `v0.4.6`: login centrado y renovado; cierre de sesión fiable con protección CSRF e invalidación de la sesión.
- `v0.4.7`: consola movible, redimensionable y ampliable sin cubrir la barra superior.
- `v0.4.8`: corrige la consola vacía al conectar y verifica su apertura en todas las páginas del panel.
- `v0.4.9`: corrige la lectura y limpieza de sesiones de terminal; evita la espera infinita en la interfaz.
- `v0.4.10`: detección real de KVM/libvirt.
- `v0.5.0`: gestión de máquinas virtuales y consola VNC.
- `v0.5.1`: identificación de servicios en los puertos abiertos.
- `v0.6.0`: pestaña Docker y menú de acciones de VM sin recortes.
- `v0.6.1`: imágenes Docker ordenadas por uso y selector para imágenes sin etiqueta.
- `v0.7.0`: visor del journal del sistema, con filtros, paginación, detalles y exportación.
- `v0.8.0`: asistente de creación y configuración inicial de máquinas KVM.
- `v0.8.1`: explorador de carpetas e ISO del servidor dentro del asistente.
- `v0.8.2`: actualización automática de estados VM/Docker y avisos temporales con historial en la campana.
- `v0.9.0`: IP en la visión general y editor de interfaces de VM con acceso a la LAN.
- `v0.9.1`: explicaciones al pasar el mouse o enfocar opciones de VM deshabilitadas.
- `v0.9.2`: detección pasiva de IP fijas en VM sin agente, incluso con macvtap.
- `v0.9.3`: expulsar ISO de CD/DVD desde almacenamiento, también para el próximo inicio.
- `v0.9.4`: indicadores de CPU y RAM del servidor en la barra superior de todas las pestañas.
- `v0.9.5`: indicadores sólo fuera del dashboard, en orden Servidor en línea → RAM → CPU.
- `v0.10.0`: gestión de actualizaciones APT del anfitrión, avisos de seguridad, planes revisados y tareas persistentes.

Para cada nueva versión:

1. Crear una rama `codex/vX.Y.Z` desde `main`.
2. Implementar y validar sin incorporar secretos ni configuración local.
3. Actualizar las notas de la versión en este directorio.
4. Crear un commit de release y el tag anotado `vX.Y.Z`.
5. Subir `main`, la rama de versión y los tags a GitHub.
6. Desplegar sólo después de crear un respaldo recuperable de la versión anterior.
- `v0.10.1`: resumen del servidor ampliado y organizado por sistema, hardware y red.
- `v0.10.2`: indicador global de conexión Ethernet/Wi-Fi con tres niveles de señal.
- `v0.10.3`: explorador de archivos, caducidad por inactividad, sesiones del servidor, SMART, energía del procesador y métricas de invitados.
- `v0.10.4`: sesiones web, gráficas de sensores, actualizaciones de invitados Debian, terminal interactiva, exploración del sistema y pestañas de servicios, almacenamiento y aplicaciones.
