#!/usr/bin/env python3
"""Programa publicaciones en una página de Facebook y una cuenta de Instagram (Graph API).

Facebook se programa de forma nativa (queda en «Publicaciones programadas»).
Instagram no permite programar por API: la pieza entra a una cola y `publicar`,
llamado por cron cada 10 min, la publica cuando llega su hora.

Uso:
  meta_social.py programar --id 07-tema --at "2026-12-10 13:00" --tipo carousel \
      --caption-file caption.txt --media URL1 URL2 ... [--solo-fb | --solo-ig]
  meta_social.py publicar          # para cron: */10 * * * *
  meta_social.py estado
  meta_social.py cancelar 07-tema

Configuración: variables de entorno o un archivo .env junto a este script
(ver .env.example). Solo biblioteca estándar de Python 3.9+.
"""
import argparse, fcntl, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

AQUI = Path(__file__).resolve().parent


def cargar_env():
    f = Path(os.environ.get("SOCIAL_ENV", AQUI / ".env"))
    if f.exists():
        for linea in f.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


cargar_env()
TOKEN = os.environ.get("META_TOKEN", "")
PAGE_ID = os.environ.get("PAGE_ID", "")
IG_USER_ID = os.environ.get("IG_USER_ID", "")
GRAPH = "https://graph.facebook.com/" + os.environ.get("GRAPH_VERSION", "v23.0")
TZ = ZoneInfo(os.environ.get("SOCIAL_TZ", "UTC"))
GRACIA = timedelta(hours=float(os.environ.get("GRACE_HOURS", "8")))
DATOS = Path(os.environ.get("SOCIAL_DATA", AQUI / "datos"))
COLA = DATOS / "schedule.json"
LOG = DATOS / "publish.log"
MAX_DIAS_FB = 28  # Facebook rechaza scheduled_publish_time a más de ~30 días
INTENTOS = 2  # uno + un reintento en la siguiente corrida del cron


# ---------- Graph API ----------

def graph(metodo, ruta, **params):
    params["access_token"] = TOKEN
    datos = urllib.parse.urlencode(params).encode()
    url = f"{GRAPH}/{ruta}"
    if metodo == "GET" or metodo == "DELETE":
        url, datos = f"{url}?{datos.decode()}", None
    # Cloudflare y otros WAF rechazan el User-Agent por defecto de urllib
    req = urllib.request.Request(url, data=datos, method=metodo, headers={"User-Agent": "meta-social/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        cuerpo = e.read().decode(errors="replace")
        try:
            err = json.loads(cuerpo)["error"]
            cuerpo = f"{err.get('message')} (code {err.get('code')}, subcode {err.get('error_subcode')})"
        except Exception:
            pass
        raise RuntimeError(f"{metodo} {ruta}: HTTP {e.code}: {cuerpo}") from None


# ---------- Facebook (programación nativa) ----------

def fb_programar(item):
    if item["type"] == "reel":
        return None  # la API no programa reels de Facebook; se comparten a mano
    cuando = int(hora_local(item["at"]).timestamp())
    fotos = [graph("POST", f"{PAGE_ID}/photos", url=u, published="false", temporary="true")["id"]
             for u in item["media"]]
    adjuntos = {f"attached_media[{i}]": json.dumps({"media_fbid": f}) for i, f in enumerate(fotos)}
    r = graph("POST", f"{PAGE_ID}/feed", message=item["caption"], published="false",
              scheduled_publish_time=str(cuando), **adjuntos)
    return r["id"]


# ---------- Instagram (publicación inmediata, la llama el cron) ----------

def ig_esperar(contenedor, tope=600):
    fin = time.time() + tope
    while time.time() < fin:
        s = graph("GET", contenedor, fields="status_code,status")
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"contenedor {contenedor}: {s.get('status')}")
        time.sleep(10)
    raise RuntimeError(f"contenedor {contenedor}: no terminó de procesarse en {tope}s")


def ig_publicar(item):
    tipo, media, caption = item["type"], item["media"], item["caption"]
    if tipo == "image":
        c = graph("POST", f"{IG_USER_ID}/media", image_url=media[0], caption=caption)["id"]
    elif tipo == "reel":
        c = graph("POST", f"{IG_USER_ID}/media", media_type="REELS", video_url=media[0],
                  caption=caption, share_to_feed="true")["id"]
    else:
        hijos = []
        for u in media:
            campo = "video_url" if u.lower().endswith((".mp4", ".mov")) else "image_url"
            extra = {"media_type": "VIDEO"} if campo == "video_url" else {}
            h = graph("POST", f"{IG_USER_ID}/media", is_carousel_item="true", **{campo: u}, **extra)["id"]
            ig_esperar(h)
            hijos.append(h)
        c = graph("POST", f"{IG_USER_ID}/media", media_type="CAROUSEL", children=",".join(hijos),
                  caption=caption)["id"]
    ig_esperar(c)
    mid = graph("POST", f"{IG_USER_ID}/media_publish", creation_id=c)["id"]
    return mid, graph("GET", mid, fields="permalink").get("permalink", "")


# ---------- Cola ----------

def hora_local(texto):
    return datetime.strptime(texto, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)


def leer_cola():
    return json.loads(COLA.read_text(encoding="utf-8")) if COLA.exists() else []


def guardar_cola(cola):
    DATOS.mkdir(parents=True, exist_ok=True)
    tmp = COLA.with_suffix(".tmp")
    tmp.write_text(json.dumps(cola, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(COLA)


def decidir(item, ahora):
    """Qué hacer con un item de IG: listo | esperar | publicar | vencido | agotado."""
    if item.get("ig") in ("hecho", "fallido", "omitido"):
        return "listo"
    at = hora_local(item["at"])
    if ahora < at:
        return "esperar"
    if ahora > at + GRACIA:
        return "vencido"
    if item.get("intentos", 0) >= INTENTOS:
        return "agotado"
    return "publicar"


def log(msg):
    DATOS.mkdir(parents=True, exist_ok=True)
    linea = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {msg}"
    print(linea)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(linea + "\n")


def avisar(asunto, cuerpo):
    """Ejecuta NOTIFY_CMD con $SUBJECT y $BODY en el entorno (correo, Telegram, ntfy...)."""
    cmd = os.environ.get("NOTIFY_CMD")
    if not cmd:
        return
    try:
        subprocess.run(cmd, shell=True, timeout=120, check=True,
                       env={**os.environ, "SUBJECT": asunto, "BODY": cuerpo})
    except Exception as e:
        log(f"aviso fallido: {e}")


def fb_permalink(post_id):
    if not post_id:
        return "Facebook: no aplica o se comparte a mano."
    try:
        r = graph("GET", post_id, fields="permalink_url,is_published")
        estado = "publicado" if r.get("is_published") else "aún NO publicado"
        return f"Facebook ({estado}): {r.get('permalink_url', post_id)}"
    except Exception as e:
        return f"Facebook: no se pudo consultar ({e})"


# ---------- Comandos ----------

def cmd_programar(a):
    cola = leer_cola()
    if any(x["id"] == a.id for x in cola):
        sys.exit(f"ya existe {a.id}; cancélalo antes o usa otro id")
    if a.tipo in ("image", "reel") and len(a.media) != 1:
        sys.exit(f"{a.tipo} lleva exactamente 1 archivo")
    if a.tipo == "carousel" and not 2 <= len(a.media) <= 10:
        sys.exit("un carrusel lleva de 2 a 10 archivos")
    at = hora_local(a.at)
    ahora = datetime.now(TZ)
    if not a.solo_ig and not (ahora + timedelta(minutes=15) <= at <= ahora + timedelta(days=MAX_DIAS_FB)):
        sys.exit(f"Facebook exige entre 15 min y {MAX_DIAS_FB} días de anticipación")
    for u in a.media:  # Meta descarga los archivos: deben ser URLs públicas
        req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": "meta-social/1.0"})
        try:
            urllib.request.urlopen(req, timeout=30)
        except Exception as e:
            sys.exit(f"{u} no es accesible públicamente: {e}")
    item = {"id": a.id, "at": a.at, "type": a.tipo,
            "caption": Path(a.caption_file).read_text(encoding="utf-8").strip(), "media": a.media}
    item["fb_post_id"] = None if a.solo_ig else fb_programar(item)
    if a.solo_fb:
        item["ig"] = "omitido"
    cola.append(item)
    guardar_cola(cola)
    fb = item["fb_post_id"] or ("reel: compártelo a mano en Facebook ese día" if a.tipo == "reel" else "omitido")
    print(f"programado {a.id} para {a.at} ({TZ.key})\n  Facebook: {fb}\n  Instagram: "
          f"{'omitido' if a.solo_fb else 'en cola; el cron lo publica'}")


def cmd_publicar(_):
    DATOS.mkdir(parents=True, exist_ok=True)
    candado = open(DATOS / ".lock", "w")
    try:  # si la corrida anterior sigue procesando un video, no publicar dos veces
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    cola = leer_cola()
    ahora = datetime.now(TZ)
    for item in cola:
        accion = decidir(item, ahora)
        if accion in ("listo", "esperar"):
            continue
        if accion in ("vencido", "agotado"):
            item["ig"] = "fallido"
            motivo = item.get("error") or f"pasó la ventana de {GRACIA} sin publicarse"
            log(f"{item['id']} FALLIDO: {motivo}")
            avisar(f"[redes] Falló: {item['id']}", f"No se publicó en Instagram {item['id']} ({item['at']}).\n"
                   f"Motivo: {motivo}\nNo se volverá a intentar.")
            guardar_cola(cola)
            continue
        item["intentos"] = item.get("intentos", 0) + 1
        guardar_cola(cola)  # el intento cuenta aunque el proceso muera a la mitad
        try:
            mid, link = ig_publicar(item)
        except Exception as e:
            item["error"] = str(e)
            log(f"{item['id']} intento {item['intentos']} falló: {e}")
            if item["intentos"] >= INTENTOS:
                item["ig"] = "fallido"
                avisar(f"[redes] Falló: {item['id']}", f"No se publicó en Instagram {item['id']} ({item['at']}).\n"
                       f"Motivo: {e}\nNo se volverá a intentar.")
            guardar_cola(cola)
            continue
        item.update(ig="hecho", ig_media_id=mid, ig_permalink=link, error=None)
        guardar_cola(cola)
        log(f"{item['id']} publicado en IG {mid} {link}")
        avisar(f"[redes] Publicado: {item['id']}",
               f"Instagram: {link}\n{fb_permalink(item.get('fb_post_id'))}")


def cmd_estado(_):
    for x in leer_cola():
        print(f"{x['at']}  {x['id']:<24} {x['type']:<8} FB={x.get('fb_post_id') or '-'}  "
              f"IG={x.get('ig', 'pendiente')}" + (f"  error: {x['error']}" if x.get("error") else ""))


def cmd_cancelar(a):
    cola = leer_cola()
    item = next((x for x in cola if x["id"] == a.id), None)
    if not item:
        sys.exit(f"no existe {a.id}")
    if item.get("ig") == "hecho":
        sys.exit(f"{a.id} ya se publicó en Instagram; bórralo desde la app")
    if item.get("fb_post_id"):
        graph("DELETE", item["fb_post_id"])
    guardar_cola([x for x in cola if x["id"] != a.id])
    print(f"cancelado {a.id}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("programar")
    pr.add_argument("--id", required=True)
    pr.add_argument("--at", required=True, help='"AAAA-MM-DD HH:MM" en SOCIAL_TZ')
    pr.add_argument("--tipo", required=True, choices=["image", "carousel", "reel"])
    pr.add_argument("--caption-file", required=True)
    pr.add_argument("--media", required=True, nargs="+", help="URLs públicas (JPEG o MP4)")
    g = pr.add_mutually_exclusive_group()
    g.add_argument("--solo-fb", action="store_true")
    g.add_argument("--solo-ig", action="store_true")
    sub.add_parser("publicar")
    sub.add_parser("estado")
    sub.add_parser("cancelar").add_argument("id")
    a = p.parse_args()
    if a.cmd != "estado" and not TOKEN:
        sys.exit("falta META_TOKEN (ver .env.example)")
    {"programar": cmd_programar, "publicar": cmd_publicar,
     "estado": cmd_estado, "cancelar": cmd_cancelar}[a.cmd](a)


if __name__ == "__main__":
    main()
