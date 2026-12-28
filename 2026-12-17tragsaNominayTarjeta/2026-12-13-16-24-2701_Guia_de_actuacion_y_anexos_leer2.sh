clear
bash 2026-12-13-16-24-2701_Guia_de_actuacion_y_anexos_leer.sh |
python -c '
import csv, sys, textwrap

widths = [5, 35, 36, 36]
for row in csv.reader(sys.stdin, delimiter=";"):
    cells = [
        textwrap.wrap(cell.strip(), width=widths[i]) or [""]
        for i, cell in enumerate(row[:4])
    ]
    height = max(map(len, cells))
    for line in range(height):
        parts = [
            cells[i][line] if line < len(cells[i]) else ""
            for i in range(4)
        ]
        print(" | ".join(parts[i].ljust(widths[i]) for i in range(4)).rstrip())
'
