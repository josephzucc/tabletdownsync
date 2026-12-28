echon () {
  logconvert="${today}convertfileactividad.log"
  n=$(date +"%Y-%m-%d-%H-%M-%S");
  b="${n}: ";
  echo "${b}${1}" >>${logconvert} 2>&1;
}

echo "ejemplo actividad_10051476_20261217_104328.csv";
logconvert="${today}convertfileactividad.log"
echo "log ${logconvert}";
echon "Buscamos el ultimo archivo con los datos de personas y companias en seguimiento";
siguiendocsv=$(ls *siguiendo.csv | sort | tail -n 1 )

while read -r file;do
  fecha="";
  txt="";
  i=1;
  while (( i != 10 ));do
    case $i in
      1)
         #echo "Leo actividad_";
         txt=${file:10};
         j=$( grep -b -o -m 1 "_" <<< "${txt}" | head -n 1 | cut -d: -f1);
         file2="${file:0: $((j+10))}";
         txt=${txt: $((j+1)) };
         #echo "Busco el _ siguiente";
         i=2
         ;;
      2) fecha="${txt:0:4}-";i=3;;
      3) fecha="${fecha}${txt:4:2}-";i=4;;
      4) fecha="${fecha}${txt:6:2}-";i=5;;
      5) fecha="${fecha}${txt:9:2}-";i=6;;
      6) fecha="${fecha}${txt:11:2}-";i=7;;
      7) fecha="${fecha}${txt:13:2}";i=10;;
    esac;
  done;
  d="${fecha}${file2}${file: -4:4}";
  ex="mv \"$file\" \"$d\"";
  echon "$ex";eval "$ex" >>$logconvert 2>&1;
  idcompany=$(ls ${d} | cut -c "30-50" | sed "s/\.txt//g; s/\.csv//g" )
  echon "recuperando idcompany ${idcompany} de ${d}";
  txtcompany=$(csvsql --tables t --query "SELECT nombre FROM t WHERE usuario like '%${idcompany}%'" $siguiendocsv | head -n 3 | tail -n +2 | sed "s/ //g" | sed "s/\.//g" );
  echon "obteniendo el texto de la compania sin espacios ${txtcompany} de ${idcompany}";
  e=$(echo ${d} | sed "s/${idcompany}/${txtcompany}/g" );
  ex2="mv \"${d}\" \"${e}\"";echon "$ex2";eval "$ex2" >>$logconvert 2>&1;
done < <(ls actividad_*.*)
