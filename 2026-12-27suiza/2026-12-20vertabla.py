import argparse, csv, io, signal, sys, textwrap

signal.signal(signal.SIGPIPE, signal.SIG_DFL)
csv.field_size_limit(sys.maxsize)

WIDTH = 121
MAX_ROWS = 20
MIN_COMODO = 4  # mínimo de caracteres útiles por celda para lectura razonable

def detect_delimiter(first_line: str) -> str:
    if "|" in first_line and first_line.count("|") >= first_line.count(","):
        return "|"
    if ";" in first_line and first_line.count(";") > first_line.count(","):
        return ";"
    return ","

def resolve_cols(all_cols, spec):
    if not spec:
        return all_cols
    selected = []
    for item in [s.strip() for s in spec.split(",") if s.strip()]:
        if item.isdigit():
            idx = int(item) - 1
            if 0 <= idx < len(all_cols):
                selected.append(all_cols[idx])
            else:
                sys.exit(f"Error: índice de columna fuera de rango: {item} (1..{len(all_cols)})")
        else:
            if item in all_cols:
                selected.append(item)
            else:
                sys.exit(f"Error: no existe la columna '{item}'")
    return selected

def calc_widths(n, total_width, weights=None):
    overhead = 1 + 3 * n
    avail = total_width - overhead
    if avail < n:
        return None  # físicamente imposible ni con 1 carácter por columna
    if not weights or len(weights) != n:
        weights = [1] * n
    s = sum(weights)
    widths = [max(1, int(avail * w / s)) for w in weights]
    diff = avail - sum(widths)
    if diff != 0:
        widths[-1] = max(1, widths[-1] + diff)
    return widths

def hline(widths, left, mid, right, fill="─"):
    return left + mid.join(fill * (w + 2) for w in widths) + right

def render_row(cells, widths):
    wrapped = []
    for val, w in zip(cells, widths):
        txt = " ".join((val or "").split())
        lines = textwrap.wrap(txt, width=w, break_long_words=True, break_on_hyphens=True) or [""]
        wrapped.append(lines)
    alto = max(len(x) for x in wrapped)
    out = []
    for r in range(alto):
        parts = [f" {(wrapped[c][r] if r < len(wrapped[c]) else ''):<{widths[c]}} " for c in range(len(widths))]
        out.append("│" + "│".join(parts) + "│")
    return out

def main():
    p = argparse.ArgumentParser(description="Muestra un CSV en tabla ajustada al ancho del terminal.")
    p.add_argument("archivo", nargs="?", help="Ruta del CSV (si se omite, lee de stdin)")
    p.add_argument("-c", "--cols", help="Columnas a mostrar separadas por coma (nombre o número 1-based)")
    p.add_argument("-w", "--weights", help="Pesos porcentuales separados por coma (ej: 15,35,50)")
    p.add_argument("-n", "--max-rows", type=int, default=MAX_ROWS, help=f"Máximo de filas (por defecto {MAX_ROWS})")
    p.add_argument("--width", type=int, default=WIDTH, help=f"Ancho del terminal (por defecto {WIDTH})")
    p.add_argument("--info", action="store_true", help="Mostrar solo separador, total y nombres de columnas")
    args = p.parse_args()

    fh = open(args.archivo, "rb") if args.archivo else sys.stdin.buffer
    with fh:
        inp = io.TextIOWrapper(fh, encoding="utf-8-sig", newline="")
        first_line = inp.readline()
        if not first_line:
            sys.exit("Archivo vacío.")

        delim = detect_delimiter(first_line)
        all_cols = [c.strip() for c in next(csv.reader([first_line], delimiter=delim))]

        print(f"Separador: '{delim}' | Total columnas: {len(all_cols)}", file=sys.stderr)
        print("Columnas: " + " | ".join(f"{i+1}:{c}" for i, c in enumerate(all_cols)), file=sys.stderr)
        if args.info:
            return

        cols = resolve_cols(all_cols, args.cols)
        weights = [float(x) for x in args.weights.split(",")] if args.weights else None
        n = len(cols)
        widths = calc_widths(n, args.width, weights)

        max_fisico = (args.width - 1) // 4
        max_comodo = (args.width - 1) // (MIN_COMODO + 3)

        if widths is None:
            print(
                f"\n[!] Imposible mostrar {n} columnas en {args.width} caracteres: "
                f"solo los bordes y espacios ya ocupan {1 + 3*n} caracteres.\n"
                f"    Máximo físico (1 char/col): {max_fisico} columnas.\n"
                f"    Máximo usable ({MIN_COMODO} chars/col): {max_comodo} columnas.\n"
                f"    Usa -c para elegir un subconjunto, por ejemplo: -c 1,5,6",
                file=sys.stderr,
            )
            sys.exit(2)

        if min(widths) < MIN_COMODO:
            print(
                f"[!] Aviso: con {n} columnas en {args.width} caracteres, algunas celdas tienen "
                f"solo {min(widths)} char(s) (recomendado <= {max_comodo} columnas).",
                file=sys.stderr,
            )

        inp.seek(0)
        reader = csv.DictReader(inp, delimiter=delim)
        reader.fieldnames = all_cols
        next(reader, None)

        print(hline(widths, "┌", "┬", "┐"))
        print("\n".join(render_row(cols, widths)))
        print(hline(widths, "├", "┼", "┤", "═"))

        rows = []
        for row in reader:
            rows.append(row)
            if len(rows) >= args.max_rows:
                break

        for i, row in enumerate(rows):
            print("\n".join(render_row([row.get(c, "") for c in cols], widths)))
            if i < len(rows) - 1:
                print(hline(widths, "├", "┼", "┤", "─"))
        print(hline(widths, "└", "┴", "┘"))

if __name__ == "__main__":
    main()
