source "$functest" >/dev/null;
gn >/dev/null;echo "${now}: Buscando fuentes que NO EXISTEN...";
export detener="${today}buscaraiactualizarfuentesdetener.txt"
echo "${now}: Para detener pon este archivo ${detener} en la carpeta";
while read -r file;do
  ba=$(basename "$file");
  gn >/dev/null;echo "${now}: Buscando $ba ...";
  file2=$(find $ds -type f -iname "${ba}" 2>/dev/null | head -n 1);
  if [[ "$file2" != "" ]];then
    gn >/dev/null;echo "${now}: Quito ${file} de las fuentes de buscarai";
    python3 buscarai.py --quitar "$file" >/dev/null;
    echo "${now}: Agrego ${file2} a las fuentes";
    python3 buscarai.py --anadir "${file2}" >/dev/null;
  else
    gn >/dev/null;echo "${now}: No he encontrado ${ba}. Busco ${ba:19}"
    file2=$(find $ds -type f -iname "${ba:19}" 2>/dev/null | head -n 1);
    if [[ "$file2" != "" ]];then
      gn >/dev/null;echo "${now}: Quito ${file} de las fuentes de buscarai";
      python3 buscarai.py --quitar "$file" >/dev/null;
      echo "${now}: Agrego ${file2} a las fuentes";
      python3 buscarai.py --anadir "${file2}" >/dev/null;
    else gn >/dev/null;echo "${now}: No he encontrado ${ba:19}."
    fi;
  fi
  salir="";
  gn >/dev/null;echo -n "${now}: Buscando archivo detener... "
  if [[ -f "${detener}" ]];then echo "Encontrado salir";break;else echo "No existe";fi;
done < <( python3 buscarai.py --fuentes | grep -i "NO EXISTE" | cut -c "7-100" | sed "s/  NO EXISTE//g" )
