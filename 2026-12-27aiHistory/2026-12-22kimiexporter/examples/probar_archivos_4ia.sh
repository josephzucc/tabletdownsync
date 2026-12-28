#!/usr/bin/env bash
# Ejecutar desde cualquier carpeta. No sobrescribe los prompts de investigación.
set -u
cd "$(dirname "$0")/.." || exit 1
tag="$(date '+%Y-%m-%d-%H-%M-%S')"
providers=(lumo chatgpt gemini claude)
inputs=()
expected=()
for ai in "${providers[@]}"; do
    file="${tag}test-${ai}.txt"
    name="aichat_${ai}_${tag}.md"
    marker="AICHAT_${ai^^}_${tag}"
    {
        printf 'Prueba breve de transporte. No investigues en Internet.\n'
        if [[ "$ai" == gemini ]]; then
            # A few thousand characters exercise a multi-paragraph rich-text composer.
            for i in $(seq 1 80); do
                printf 'Línea de control %03d: esta línea comprueba la inserción completa de texto.\n' "$i"
            done
        fi
        printf 'Crea un archivo real descargable llamado «%s», con exactamente este contenido: %s_FILE\n' "$name" "$marker"
        if [[ "$ai" == chatgpt ]]; then
            printf 'Crea además «aichat_chatgpt_%s_second.txt» con %s_FILE y «aichat_chatgpt_%s.zip» que contenga esos dos archivos.\n' "$tag" "$marker" "$tag"
        fi
        printf 'En tu respuesta final, escribe exactamente este identificador: %s_ANSWER.\n' "$marker"
    } > "$file"
    inputs+=("$ai=$file")
    expected+=(--expect-file "$ai=$name")
    if [[ "$ai" == chatgpt ]]; then
        expected+=(--expect-file "$ai=aichat_chatgpt_${tag}_second.txt" --expect-file "$ai=aichat_chatgpt_${tag}.zip")
    fi
done
log="${tag}prueba-archivos-4ia.log"
echo "Prueba: $tag. Registro: $log"
echo "Mantén Firefox en primer plano y pulsa Descargar si el sitio lo solicita."
# stderr includes progress. stdout is also logged. tee preserves the live progress.
python3 aichat.py ask-many --question-files "${inputs[@]}" "${expected[@]}" \
    --files --debug --keep-tab --timeout 600 --download-wait "${AICHAT_TEST_WAIT:-180}" 2>&1 | tee "$log"
rc=${PIPESTATUS[0]}
python3 tests/check_named_multi.py --tag "$tag" 2>&1 | tee -a "$log"
check=${PIPESTATUS[0]}
echo "Código aichat: $rc; comprobación: $check; log: $log"
exit "$check"
