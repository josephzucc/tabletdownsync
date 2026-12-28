#logprueba="$(date +%Y-%m-%d-%H-%M-%S)aichatpruebas.log"

python3 aichat.py test-providers \
  --ai claude lumo gemini chatgpt \
  --timeout 300 \
  --download-wait 75 \
  >"$logprueba" 2>&1

python3 aichat.py jobs --limit 50

python3 aichat.py jobs --step first --limit 20

python3 aichat.py jobs --step continue --limit 20

python3 aichat.py jobs --step file --limit 20
