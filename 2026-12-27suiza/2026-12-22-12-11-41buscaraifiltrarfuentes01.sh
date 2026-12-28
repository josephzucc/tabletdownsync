source "$functest" >/dev/null;
echo "Ejecutar con source file.sh. Sino no funciona"
export ex1="bash 2026-12-21-11-08-41listardocs.sh | grep \"^${ano}-${mes}-\" | sort -r | tail -n +2";
export ex2="python3 buscarai.py --fuentes | cut -c \"7-200\" | sed \"s/ ok//g\" | sed \"s/ prefijo: 1 archivo(s)//g\"";
echo "Ver en for mes in el mes inicio y el mes final del ano";
export ano="2026";
for mes in {11..10};do
  export mes=$mes;
  gn >/dev/null;
  echo "${now}: Buscando ${ano}-${mes} ....";
  #echo "$ex1"
  #eval ${ex1};
  cant2=$(eval "$ex1" | wc -l);gn >/dev/null;echo "${now}: Cantidad archivos localizados ${ano} ${mes}: ${cant2}"
  while read -r add;do
    gn >/dev/null;echo "${now}: Filtro por ${add}"
    cant=$(eval "$ex2" | grep "${add}" | wc -l);
    if (( cant == 0 ));then gn >/dev/null;echo "${now}: Buqueda $add cant ${cant}";fi;
  done < <( eval "$ex1" );
done
