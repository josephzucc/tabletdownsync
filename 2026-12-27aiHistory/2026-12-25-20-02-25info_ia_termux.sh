#!/data/data/com.termux/files/usr/bin/bash
# info_ia_termux.sh — Recoge los datos de tu tablet para elegir el mejor modelo de IA local.
#
# Uso:    bash info_ia_termux.sh            informe normal (tarda unos segundos)
#         bash info_ia_termux.sh --bench    además mide la velocidad con llama-bench (si lo tienes; tarda unos minutos)
#
# Muestra el informe en pantalla y lo guarda en  ~/info_ia_termux.txt  (puedes abrirlo y pegarlo en el chat).
# Solo LEE información: no instala ni borra nada. Si Ollama no está en marcha, lo arranca un momento para
# preguntarle qué modelos tiene y lo vuelve a parar al terminar.
#
# Qué incluye: modelo de tablet y Android, procesador, memoria, espacio en disco, modelos de Ollama,
# archivos .gguf, llama.cpp, tesseract y la configuración de buscarai. No incluye contraseñas ni datos personales.

SALIDA="${SALIDA:-$HOME/info_ia_termux.txt}"
BENCH=0
[ "$1" = "--bench" ] && BENCH=1

titulo() { printf '\n==== %s ====\n' "$1"; }
existe() { command -v "$1" >/dev/null 2>&1; }
gb() { awk -v b="$1" 'BEGIN { printf "%.2f GB", b / 1073741824 }'; }

principal() {
  echo "Informe de IA local para Termux — $(date '+%Y-%m-%d %H:%M:%S')"

  # ------------------------------------------------------------------ dispositivo
  titulo "1. TABLET Y SISTEMA"
  if existe getprop; then
    for p in ro.product.manufacturer ro.product.model ro.product.device ro.build.version.release \
             ro.build.version.sdk ro.product.cpu.abi ro.board.platform ro.hardware ro.soc.manufacturer ro.soc.model; do
      v="$(getprop "$p" 2>/dev/null)"
      [ -n "$v" ] && printf '  %-28s %s\n' "$p" "$v"
    done
  else
    echo "  (getprop no disponible)"
  fi
  echo "  kernel: $(uname -srm)"
  existe python3 && echo "  python: $(python3 --version 2>&1)"

  # ------------------------------------------------------------------ procesador
  titulo "2. PROCESADOR"
  echo "  núcleos: $(nproc 2>/dev/null || grep -c '^processor' /proc/cpuinfo)"
  frec="$(for c in /sys/devices/system/cpu/cpu[0-9]*; do
    f="$c/cpufreq/cpuinfo_max_freq"
    [ -r "$f" ] && echo "$(basename "$c") $(( $(cat "$f") / 1000 ))"
  done | awk '{ n[$2]++ } END { for (m in n) print m, n[m] }' | sort -rn |
    while read -r mhz n; do echo "  $n núcleo(s) a hasta $mhz MHz"; done)"
  if [ -n "$frec" ]; then echo "$frec"; else echo "  (Android no deja leer las frecuencias de cada núcleo)"; fi
  caract="$(grep -m1 -iE '^(Features|flags)' /proc/cpuinfo 2>/dev/null | cut -d: -f2)"
  util=""
  for k in fphp asimdhp asimddp i8mm bf16 sve sve2 avx2 avx512f; do
    case " $caract " in *" $k "*) util="$util $k" ;; esac
  done
  echo "  instrucciones que aceleran la IA:${util:- (ninguna de las habituales detectada)}"

  # ------------------------------------------------------------------ memoria
  titulo "3. MEMORIA RAM (lo que importa para elegir modelo es 'MemAvailable')"
  awk '/^(MemTotal|MemAvailable|MemFree|SwapTotal|SwapFree):/ { printf "  %-14s %6.2f GB\n", $1, $2 / 1048576 }' /proc/meminfo
  echo "  (Para medir bien, cierra las apps pesadas antes de ejecutar este script.)"

  # ------------------------------------------------------------------ disco
  titulo "4. ESPACIO EN DISCO"
  df -h "$HOME" 2>/dev/null
  if [ -d "$HOME/storage/shared" ]; then
    df -h "$HOME/storage/shared/" 2>/dev/null | tail -n +2
  else
    echo "  (sin acceso a ~/storage: si quieres que mire Descargas y la tarjeta, ejecuta termux-setup-storage)"
  fi

  # ------------------------------------------------------------------ ollama
  titulo "5. OLLAMA"
  if existe ollama; then
    echo "  $(ollama --version 2>&1 | grep -i version | head -1)"
    URL="${OLLAMA_HOST:-127.0.0.1:11434}"
    case "$URL" in http*) ;; *) URL="http://$URL" ;; esac
    responde() { python3 -c "import sys,urllib.request; urllib.request.urlopen(sys.argv[1] + '/api/tags', timeout=2)" "$URL" 2>/dev/null; }
    ARRANCADO=0
    if ! responde; then
      echo "  (Ollama no estaba en marcha: lo arranco un momento para ver sus modelos)"
      ollama serve >/dev/null 2>&1 &
      PID_OLLAMA=$!
      ARRANCADO=1
      for _ in $(seq 1 30); do sleep 0.5; responde && break; done
    fi
    if responde; then
      python3 - "$URL" <<'PY'
import json, sys, urllib.request
url = sys.argv[1].rstrip("/")
def get(ruta, datos=None):
    peticion = urllib.request.Request(url + ruta, data=json.dumps(datos).encode() if datos else None,
                                      headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(peticion, timeout=30))
try:
    modelos = get("/api/tags").get("models", [])
except Exception as e:
    print("  no se pudo leer la lista de modelos:", e)
    sys.exit()
if not modelos:
    print("  Ollama no tiene ningún modelo descargado.")
for m in sorted(modelos, key=lambda x: x.get("size", 0)):
    d = m.get("details", {})
    capacidades, contexto = "?", "?"
    try:
        s = get("/api/show", {"model": m["name"], "name": m["name"]})
        capacidades = ",".join(s.get("capabilities", [])) or "?"
        for k, v in (s.get("model_info") or {}).items():
            if k.endswith(".context_length"):
                contexto = v
    except Exception:
        pass
    print(f"  {m['name']:<40} {m.get('size', 0) / 1e9:5.2f} GB  familia={d.get('family', '?')}  "
          f"parámetros={d.get('parameter_size', '?')}  cuantización={d.get('quantization_level', '?')}  "
          f"contexto={contexto}  capacidades={capacidades}")
PY
    else
      echo "  No he conseguido que Ollama responda. Prueba:  ollama serve   y vuelve a ejecutar este script."
    fi
    d="${OLLAMA_MODELS:-$HOME/.ollama/models}"
    [ -d "$d" ] && echo "  carpeta de modelos: $d ($(du -sh "$d" 2>/dev/null | cut -f1))"
    if [ "$ARRANCADO" = 1 ]; then
      kill "$PID_OLLAMA" 2>/dev/null
      wait "$PID_OLLAMA" 2>/dev/null
      echo "  (he vuelto a parar Ollama)"
    fi
  else
    echo "  Ollama no está instalado."
  fi

  # ------------------------------------------------------------------ gguf
  titulo "6. ARCHIVOS .gguf (modelos para llama.cpp)"
  bases="$HOME"
  if [ -d "$HOME/storage/shared" ]; then bases="$bases $HOME/storage/shared"; elif [ -d /sdcard ]; then bases="$bases /sdcard"; fi
  encontrados="$(find -H $bases -maxdepth 6 -type f -iname '*.gguf' -size +5M 2>/dev/null |
                   while read -r f; do readlink -f "$f"; done | sort -u)"
  if [ -n "$encontrados" ]; then
    echo "$encontrados" | while read -r f; do printf '  %s  %s\n' "$(gb "$(stat -c %s "$f")")" "$f"; done
  else
    echo "  No he encontrado ningún .gguf (busqué en tu carpeta de Termux, Descargas y la tarjeta)."
  fi

  # ------------------------------------------------------------------ llama.cpp
  titulo "7. LLAMA.CPP"
  hay=0
  for b in llama-server llama-cli llama-bench llama-embedding; do
    existe "$b" && { printf '  %-16s %s\n' "$b" "$(command -v "$b")"; hay=1; }
  done
  [ "$hay" = 0 ] && echo "  llama.cpp no está instalado (pkg install llama-cpp)."
  existe llama-server && llama-server --version 2>&1 | head -3 | sed 's/^/  /'
  python3 - <<'PY'
import json, urllib.request
vivo = False
for puerto, nombre in ((8784, "buscarai: embeddings"), (8785, "buscarai: resumen"), (8080, "llama-server por defecto")):
    base = f"http://127.0.0.1:{puerto}"
    try:
        urllib.request.urlopen(base + "/health", timeout=2)
    except Exception:
        continue
    vivo, modelo = True, "?"
    try:
        r = json.load(urllib.request.urlopen(base + "/v1/models", timeout=3))
        modelo = ", ".join(m.get("id", "?") for m in r.get("data", []))
    except Exception:
        pass
    print(f"  servidor en el puerto {puerto} ({nombre}): EN MARCHA · modelo: {modelo}")
if not vivo:
    print("  (ningún llama-server en marcha ahora mismo)")
PY

  # ------------------------------------------------------------------ otras herramientas
  titulo "8. OTRAS HERRAMIENTAS"
  if existe tesseract; then
    echo "  tesseract: $(tesseract --version 2>&1 | head -1)"
    echo "  idiomas: $(tesseract --list-langs 2>/dev/null | tail -n +2 | tr '\n' ' ')"
  else
    echo "  tesseract: no instalado"
  fi
  if existe python3; then
    python3 - <<'PY'
import importlib.util
for modulo in ("numpy", "llama_cpp", "onnxruntime", "torch", "transformers", "sentence_transformers", "PIL", "pytesseract", "cv2"):
    print(f"  python · {modulo:<22}", "instalado" if importlib.util.find_spec(modulo) else "no")
PY
  fi

  # ------------------------------------------------------------------ buscarai
  titulo "9. BUSCARAI"
  ruta="$(find -H "$HOME" -maxdepth 3 -name buscarai.py -type f 2>/dev/null | head -1)"
  if [ -n "$ruta" ]; then
    echo "  buscarai.py: $ruta ($(grep -m1 '^VERSION' "$ruta" 2>/dev/null))"
  else
    echo "  (no encuentro buscarai.py en tu carpeta de Termux)"
  fi
  if [ -f "$HOME/buscarai/semantica.json" ]; then
    echo "  semantica.json:"
    sed 's/^/    /' "$HOME/buscarai/semantica.json"
  else
    echo "  sin ~/buscarai/semantica.json (usa la configuración por defecto)"
  fi
  [ -f "$HOME/buscarai/fuentes.txt" ] && { echo "  fuentes:"; grep -v '^#' "$HOME/buscarai/fuentes.txt" | grep -v '^$' | sed 's/^/    /'; }
  [ -d "$HOME/buscarai/semantica" ] && echo "  índice de la búsqueda por significado: $(du -sh "$HOME/buscarai/semantica" 2>/dev/null | cut -f1)"

  # ------------------------------------------------------------------ velocidad (opcional)
  if [ "$BENCH" = 1 ]; then
    titulo "10. VELOCIDAD (llama-bench)"
    if existe llama-bench && [ -n "$encontrados" ]; then
      modelo="$(echo "$encontrados" | while read -r f; do
                  case "$(basename "$f" | tr 'A-Z' 'a-z')" in *embed*|*e5*|*minilm*|*bge*) continue ;; esac
                  [ "$(stat -c %s "$f")" -gt 100000000 ] && echo "$(stat -c %s "$f") $f"
                done | sort -n | head -1 | cut -d' ' -f2-)"
      if [ -n "$modelo" ]; then
        echo "  modelo de prueba (el más pequeño de chat): $modelo"
        timeout 300 llama-bench -m "$modelo" -p 64 -n 16 -t "$(nproc)" 2>&1 | tail -8 | sed 's/^/  /'
      else
        echo "  No hay ningún .gguf de chat para medir."
      fi
    else
      echo "  Hace falta llama-bench y algún .gguf (no los tienes)."
    fi
  fi

  titulo "FIN"
  echo "  Informe guardado en: $SALIDA"
  echo "  Pega su contenido en el chat (ábrelo con:  cat $SALIDA)."
}

principal 2>&1 | tee "$SALIDA"
