d=$(mktemp);i=0;
while read -r line;do
case $i in
0) if [[ "${line:0:3}" == "1. " ]];then i=1;fi;;
1) if [[ "${line:0:3}" == "1. " ]];then i=2;fi;;
2) if [[ "${line:0:17}" != "Regla de decisión" ]];then
actuacion=$(echo "${line:8:115}" | sed "s/;/ /g" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//' );
cuando=$(echo ${line:123:94} | sed "s/;/ /g" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//' );
orden=$(echo ${line:0:8} | sed 's/^[[:space:]]*//; s/[[:space:]]*$//' );
resultado=$(echo "${line:217}" | sed "s/;/ /g" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//' );
echo "${orden};${actuacion};${cuando};${resultado}" >>$d;else break;fi;;esac;done < <( pandoc 2026-12-13-16-24-2701_Guia_de_actuacion_y_anexos.md -t plain | grep -v '^[[:space:]]*$' | grep -v -- '------' );cat $d;rm $d
