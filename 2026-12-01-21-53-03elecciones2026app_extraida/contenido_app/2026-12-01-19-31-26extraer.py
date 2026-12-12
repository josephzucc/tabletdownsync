import csv
import json
import tarfile

GZ_PATH = "2026-12-01-19-06-00datos_extraidos_app.tar.gz"


def parse_json_resiliente(raw: bytes):
  txt = raw.decode("utf-8", errors="replace").lstrip("\ufeff")
  starts = [i for i in (txt.find("{"), txt.find("[")) if i != -1]
  if not starts:
    return None
  sub = txt[min(starts) :]
  dec = json.JSONDecoder()
  try:
    obj, _ = dec.raw_decode(sub)
    return obj
  except json.JSONDecodeError:
    last = max(sub.rfind("}"), sub.rfind("]"))
    if last == -1:
      return None
    cand = sub[: last + 1]
    stack, in_str, esc = [], False, False
    for ch in cand:
      if esc:
        esc = False
        continue
      if ch == "\\":
        esc = True
        continue
      if ch == '"':
        in_str = not in_str
        continue
      if not in_str:
        if ch in "{[":
          stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack and stack[-1] == ch:
          stack.pop()
    try:
      return json.loads(cand + "".join(reversed(stack)))
    except Exception:
      return None


def g(d, *keys):
  cur = d
  for k in keys:
    if not isinstance(cur, dict):
      return None
    cur = cur.get(k)
  return cur


with tarfile.open(GZ_PATH, "r:gz") as tf:
  partidos_obj = parse_json_resiliente(
      tf.extractfile(
          tf.getmember(
              "extraido_datos_app/sources/package-dist/backend-difu/nomenclator/getPartidosColorAgrup"
          )
      ).read()
  )
  party_lookup = {}
  for el in (partidos_obj or {}).get("elecciones", []):
    if el.get("eleccion") == 2:
      for conv_k, conv_v in el.get("convocatoria", {}).items():
        for pid, pinfo in conv_v.get("partidos", {}).items():
          party_lookup.setdefault(str(pid), {})[conv_k] = pinfo

  # Recorrer todos los archivos de getScopeData y exportar scope + mapa
  scope_resumen_rows = []
  scope_partidos_rows = []
  scope_files = [
      m
      for m in tf.getmembers()
      if m.isfile() and "/backend-difu/scope/data/getScopeData/" in m.name
  ]

  for m in scope_files:
    obj = parse_json_resiliente(tf.extractfile(m).read())
    if not isinstance(obj, dict):
      continue
    items = []
    if isinstance(obj.get("scope"), dict):
      items.append(obj["scope"])
    if isinstance(obj.get("mapa"), list):
      items.extend([x for x in obj["mapa"] if isinstance(x, dict)])

    for item in items:
      esc = item.get("escrutinio") or {}
      scope_resumen_rows.append({
          "archivo": m.name.split("getScopeData/", 1)[-1],
          "codigo": item.get("codigo"),
          "nombre": item.get("nombre"),
          "nivel": item.get("nivel"),
          "num_mesas": item.get("numMesas"),
          "mesas_escrutadas": g(esc, "mesasEscrutadas", "def"),
          "censo_ine": item.get("censoINE"),
          "censo_noche": item.get("censoNoche"),
          "votos_totales": g(esc, "votosTotales", "def"),
          "votos_validos": g(esc, "votosValidos", "def"),
          "votos_partidos": g(esc, "votosPartidos", "def"),
          "votos_blancos": g(esc, "votosBlancos", "def"),
          "votos_nulos": g(esc, "votosNulos", "def"),
          "abstencion": g(esc, "abstencion", "def"),
          "participacion_pct": g(esc, "participacion", "def"),
      })
      for pt in esc.get("partidos") or []:
        pid = str(pt.get("codigo"))
        info = (
            party_lookup.get(pid, {}).get("11-26")
            or party_lookup.get(pid, {}).get("07-23")
            or {}
        )
        scope_partidos_rows.append({
            "archivo": m.name.split("getScopeData/", 1)[-1],
            "codigo_ambito": item.get("codigo"),
            "nombre_ambito": item.get("nombre"),
            "nivel": item.get("nivel"),
            "codigo_partido": pid,
            "siglas": info.get("siglas", ""),
            "nombre_partido": info.get("nombre", ""),
            "votos": g(pt, "votos", "def"),
            "porcentaje": g(pt, "porcentaje", "def"),
            "cargos_escanos": g(pt, "cargos", "def"),
        })

  if scope_resumen_rows:
    with open("todos_ambitos_29n.csv", "w", newline="", encoding="utf-8") as f:
      w = csv.DictWriter(f, fieldnames=list(scope_resumen_rows[0].keys()))
      w.writeheader()
      w.writerows(scope_resumen_rows)

  if scope_partidos_rows:
    with open("todos_partidos_29n.csv", "w", newline="", encoding="utf-8") as f:
      w = csv.DictWriter(f, fieldnames=list(scope_partidos_rows[0].keys()))
      w.writeheader()
      w.writerows(scope_partidos_rows)

  print(
      f"Ambitos: {len(scope_resumen_rows)} | Partidos en ambitos:"
      f" {len(scope_partidos_rows)}"
  )
