cd "$HOME/storage/shared/Download/DownloadSync/2026-12-19aiHistory/2026-12-19kimiexporter"

python3 aichat.py --version

python3 aichat.py jobs --limit 50

python3 aichat.py collect-files --job b5cf96f77dc84738b9334d37ada5b68d --name 01_demanda_microsoft_legacy_suiza.md

python3 aichat.py collect-files  --job 7849fdb3986a49b8833fbfd5a6b75270 --name 02_oportunidades_soberania_digital.md

python3 aichat.py collect-files --job 40da610375244c1a93c941c0d063a218 --name 03_diseno_servicios_y_pruebas.md

python3 aichat.py collect-files --job 24838a3735a54df0a9fa1020d07fe9bd --name 04_vigilancia_y_validacion_comercial.md
