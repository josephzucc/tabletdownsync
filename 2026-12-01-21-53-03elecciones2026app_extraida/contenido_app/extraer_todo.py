import json
import os
import re
import struct
import tarfile

# Ajusta estas rutas si están en otra carpeta (p. ej. /sdcard/Download/app.asar)
ASAR_PATH = "app.asar"
LIST_PATH = "2026-12-01-18-17-34lista_asar.txt"
OUT_DIR = "extraido_datos_app"
ARCHIVE_NAME = "datos_extraidos_app.tar.gz"


def get_asar_payload_start(asar_path):
  with open(asar_path, "rb") as f:
    # Un archivo ASAR empieza con 4 uint32 little-endian;
    # el 4.º valor indica la longitud del JSON de cabecera.
    _, _, _, header_json_len = struct.unpack("<4I", f.read(16))
    return 16 + header_json_len


def should_extract(path):
  if "/backend-difu/" in path:
    return True
  if "/shared-assets/maps/" in path and (
      path.endswith(".json") or path.endswith(".geojson")
  ):
    return True
  if path == "/package.json":
    return True
  return False


def inspect_content(raw_bytes):
  text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff").strip()
  if not text:
    return {"type": "empty", "bytes": len(raw_bytes)}
  try:
    parsed = json.loads(text)
    if isinstance(parsed, dict):
      return {
          "type": "json_dict",
          "bytes": len(raw_bytes),
          "keys": list(parsed.keys())[:25],
          "sample": str(parsed)[:400],
      }
    elif isinstance(parsed, list):
      first_keys = (
          list(parsed[0].keys())[:25]
          if (parsed and isinstance(parsed[0], dict))
          else None
      )
      return {
          "type": "json_list",
          "bytes": len(raw_bytes),
          "len": len(parsed),
          "first_item_keys": first_keys,
          "sample": str(parsed[:2])[:400],
      }
    else:
      return {
          "type": f"json_{type(parsed).__name__}",
          "bytes": len(raw_bytes),
          "sample": str(parsed)[:300],
      }
  except Exception:
    return {
        "type": "text_or_compact",
        "bytes": len(raw_bytes),
        "preview": text[:400],
    }


def main():
  if not os.path.exists(ASAR_PATH):
    print(f"ERROR: No se encuentra '{ASAR_PATH}'.")
    return
  if not os.path.exists(LIST_PATH):
    print(f"ERROR: No se encuentra '{LIST_PATH}'.")
    return

  os.makedirs(OUT_DIR, exist_ok=True)
  payload_start = get_asar_payload_start(ASAR_PATH)
  line_re = re.compile(r"^\s*(\d+)\s+off=(\d+)\s+(.+?)\s*$")

  manifest = []
  total_extracted = 0
  total_bytes = 0

  with (
      open(ASAR_PATH, "rb") as asar_f,
      open(LIST_PATH, "r", encoding="utf-8", errors="replace") as list_f,
  ):
    for line in list_f:
      m = line_re.match(line)
      if not m:
        continue
      size = int(m.group(1))
      off = int(m.group(2))
      path = m.group(3)

      if not should_extract(path):
        continue

      asar_f.seek(payload_start + off)
      raw = asar_f.read(size)

      rel_path = path.lstrip("/")
      out_file = os.path.join(OUT_DIR, rel_path)
      os.makedirs(os.path.dirname(out_file), exist_ok=True)

      with open(out_file, "wb") as out_f:
        out_f.write(raw)

      info = inspect_content(raw)
      info["path"] = path
      info["offset"] = off
      info["saved_as"] = out_file
      manifest.append(info)

      total_extracted += 1
      total_bytes += len(raw)

  summary_path = os.path.join(OUT_DIR, "_resumen_estructura.json")
  with open(summary_path, "w", encoding="utf-8") as sf:
    json.dump(manifest, sf, ensure_ascii=False, indent=2)

  with tarfile.open(ARCHIVE_NAME, "w:gz") as tar:
    tar.add(OUT_DIR, arcname=os.path.basename(OUT_DIR))

  print(f"Archivos extraídos: {total_extracted} ({total_bytes} bytes)")
  print(f"Resumen guardado en: {summary_path}")
  print(f"Paquete listo: {ARCHIVE_NAME}")


if __name__ == "__main__":
  main()
