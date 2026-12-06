---
name: programar-redes-meta
description: >
  Programa publicaciones orgánicas en una página de Facebook y una cuenta de Instagram
  profesional con la Graph API de Meta, sin Business Suite ni servicios de pago: imagen,
  carrusel y reel. Facebook queda programado de forma nativa; Instagram, que no se puede
  programar por API, se publica desde una cola con cron, con un reintento y aviso por correo,
  Telegram o ntfy. Úsala cuando pidan "programa este post", "programa el carrusel en
  Facebook e Instagram", "publica en Instagram por API", "calendario de publicaciones",
  "qué hay programado", "cancela la publicación" o automatizar redes sociales con Meta.
license: MIT
metadata:
  version: "1.0.0"
---

# Programar publicaciones en Facebook e Instagram (Graph API)

Todo pasa por `scripts/meta_social.py` (Python 3.9+, solo biblioteca estándar).

## Regla de oro

Publicar es público y difícil de deshacer. **Nada se programa sin un «sí» explícito del
usuario** sobre la pieza final: archivos, caption, fecha y hora. Un comentario con cambios no
es aprobación: se corrige y se vuelve a pedir.

## Cómo funciona

| Red | Imagen | Carrusel (2 a 10) | Reel |
|---|---|---|---|
| Facebook | programado nativo | programado nativo | **no se puede por API**: avisar que se comparta a mano ese día |
| Instagram | cola + cron | cola + cron | cola + cron |

- **Facebook:** sube cada foto con `published=false&temporary=true` y crea el post en `/{page}/feed`
  con `attached_media` y `scheduled_publish_time`. Aparece en «Publicaciones programadas» y se
  puede editar desde Meta Business Suite.
- **Instagram:** `programar` guarda la pieza en `datos/schedule.json`. El cron llama a `publicar`
  cada 10 minutos. Al llegar la hora crea el contenedor, espera `status_code=FINISHED` y llama
  a `media_publish`.
  - Si falla, reintenta en la siguiente corrida. Si vuelve a fallar, o si pasan `GRACE_HOURS`,
    se marca como fallida y avisa.
  - Al publicar avisa con los enlaces de Instagram y de Facebook.
  - Un candado evita que dos corridas publiquen lo mismo.

## Puesta en marcha (una sola vez)

1. **App de Meta** (tipo Business) con los permisos `pages_manage_posts`, `pages_read_engagement`,
   `instagram_basic`, `instagram_content_publish` y `business_management`. La cuenta de Instagram
   debe ser profesional y estar vinculada a la página.
2. **Token de página sin caducidad.** La opción más estable es un usuario del sistema en
   Business Manager con la página y la cuenta de Instagram asignadas. Otra opción: un token de
   usuario de larga duración y luego `GET /me/accounts`, que devuelve un token de página que no
   caduca.
3. **IDs.**
   - `PAGE_ID`: sale de `GET /me/accounts`.
   - `IG_USER_ID`: sale de `GET /{PAGE_ID}?fields=instagram_business_account`.
4. Copia `scripts/.env.example` a `scripts/.env`, llénalo y ponle `chmod 600`.
5. **Prueba:** `python3 scripts/test_meta_social.py` debe imprimir `ok`, y
   `python3 scripts/meta_social.py estado` no debe dar error.
6. **Cron** en un servidor que siempre esté encendido, no en la laptop:
   `*/10 * * * * /usr/bin/python3 /ruta/scripts/meta_social.py publicar >/dev/null 2>&1`

## Archivos: deben ser URLs públicas

Meta descarga los archivos por su cuenta, así que no acepta rutas locales. Súbelos a un bucket o a
una carpeta pública de tu servidor. El script comprueba con `HEAD` que cada URL responda.

- **Imagen:** JPEG. 1080×1350 (4:5) es el formato que más ocupa en el feed. Instagram acepta
  relaciones de aspecto entre 4:5 y 1.91:1.
- **Reel:** MP4 H.264 con audio AAC, 9:16 (1080×1920), entre 3 s y 15 min.
- **Carrusel:** todas las láminas con la misma proporción. Instagram recorta según la primera.

## Uso

```bash
S=scripts/meta_social.py
python3 $S programar --id 07-tema --at "2026-12-10 13:00" --tipo carousel \
    --caption-file caption.txt --media https://cdn.ejemplo.com/07-1.jpg https://cdn.ejemplo.com/07-2.jpg
python3 $S programar --id 08-reel --at "2026-12-11 13:00" --tipo reel \
    --caption-file caption.txt --media https://cdn.ejemplo.com/08.mp4
python3 $S estado            # lo programado y lo publicado
python3 $S cancelar 07-tema  # borra el programado de FB y lo saca de la cola
```

- `--at` va en la zona `SOCIAL_TZ`. Facebook pide entre 15 minutos y unos 30 días de anticipación;
  el script limita a 28 días.
- `--solo-fb` o `--solo-ig` publican en una sola red.
- Para cambiar una pieza ya programada: `cancelar` y volver a `programar` con otro `--id`.
- Tras confirmar, responde al usuario con el id, la fecha y hora y el `fb_post_id`. Si es un reel,
  recuérdale que lo comparta a mano en Facebook.

## Lo que la API no hace (no prometerlo)

- **Programar en Instagram:** no existe. Por eso está la cola con cron.
- **Programar reels en Facebook:** `/videos` con `scheduled_publish_time` da `upload_failed` y
  `video_reels` da el error 3809004.
- **Compartir un post a la historia** con el sticker que enlaza al post: la API solo publica
  historias sueltas (`media_type=STORIES`), que no es lo mismo. No las publiques sin que el
  usuario las pida.
- **Música con licencia de la biblioteca de Instagram:** no está disponible por API. El audio
  tiene que venir en el MP4.
- **Etiquetar productos o colaboradores:** el colaborador se puede invitar con `collaborators`
  en el contenedor, pero no está en este script.

## Problemas conocidos

- **Límite de Instagram:** 100 publicaciones por API cada 24 horas. Se consulta con
  `GET /{IG_USER_ID}/content_publishing_limit`.
- **Error 9004 o "media could not be fetched":** la URL no es pública, redirige, o un WAF bloquea
  a Meta. Prueba la URL en una ventana de incógnito.
- **403 de Cloudflare al User-Agent `Python-urllib`:** el script manda `meta-social/1.0`.
- **Error 190:** token vencido o revocado. Error 10 o 200: falta un permiso, o la página o la
  cuenta no están asignadas al usuario del sistema.
- **Reel atascado en `IN_PROGRESS`:** el script espera hasta 10 minutos. Si se acaba el tiempo,
  revisa el códec (H.264/AAC) y el tamaño.
- **El caption de Instagram** admite 2,200 caracteres, 30 hashtags y 20 menciones. Los enlaces
  no son clicables.
- **Horario:** el servidor suele estar en UTC. El script convierte desde `SOCIAL_TZ`, así que
  no hace falta cambiar la zona del sistema.

## Flujo recomendado con diseño

1. Proponer la pieza: imágenes o MP4, caption completo y fecha sugerida. Por defecto, el día
   siguiente libre a la hora habitual de la cuenta. `estado` muestra lo que ya está ocupado.
2. Esperar el «sí».
3. Subir los archivos a la URL pública, `programar` y confirmar con el id y la hora.
4. Revisar `datos/publish.log` si no llega el aviso.
