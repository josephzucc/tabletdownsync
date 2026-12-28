logprueba="$(date +%Y-%m-%d-%H-%M-%S)aichatpruebas.log"

python3 aichat.py ask-many \
  --question-files \
  examples/preguntas/lumo.txt \
  examples/preguntas/chatgpt.txt \
  examples/preguntas/gemini.txt \
  examples/preguntas/claude.txt \
  examples/preguntas/kimi.txt \
  --no-files --debug --keep-tab --timeout 120 \
  2>&1 | tee "$logprueba"
