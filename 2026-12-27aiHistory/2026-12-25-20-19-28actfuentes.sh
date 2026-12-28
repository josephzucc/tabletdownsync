d=$(mktemp)
python3 buscarai.py --fuentes >$d
rm "$d"
