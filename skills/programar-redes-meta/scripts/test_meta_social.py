"""Prueba la decisión de la cola sin tocar la red: python3 test_meta_social.py"""
import os
from datetime import datetime, timedelta

os.environ.update(SOCIAL_TZ="America/Mexico_City", GRACE_HOURS="8", SOCIAL_ENV="/nonexistent")
import meta_social as m

at = "2026-12-10 13:00"
t = m.hora_local(at)
item = {"id": "x", "at": at}
assert m.decidir(item, t - timedelta(minutes=1)) == "esperar"
assert m.decidir(item, t) == "publicar"
assert m.decidir(item, t + timedelta(hours=7, minutes=59)) == "publicar"
assert m.decidir(item, t + timedelta(hours=8, minutes=1)) == "vencido"
assert m.decidir({**item, "intentos": 1}, t) == "publicar"
assert m.decidir({**item, "intentos": 2}, t) == "agotado"
for estado in ("hecho", "fallido", "omitido"):
    assert m.decidir({**item, "ig": estado}, t) == "listo"
# la hora se interpreta en SOCIAL_TZ (CDMX = UTC-6)
assert m.hora_local(at).utcoffset() == timedelta(hours=-6)
print("ok")
