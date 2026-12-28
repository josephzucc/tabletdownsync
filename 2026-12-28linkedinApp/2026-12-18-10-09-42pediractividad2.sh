echon () { logpediractividad2="${today}pediractividad2.log";n=$(date +"%Y-%m-%d-%H-%M-%S");b="${n}: ";echo "${b}${1}" >>${logpediractividad2} 2>&1; }

logpediractividad2="${today}pediractividad2.log"
echon "logpediractividad $logpediractividad2";

source "$functest";
gn;
listapeticiones="${now}listapeticioneslinkedin.txt"
echon "Genero archivo temporal auxiliar para ejecutar las ordenes bash"
d=$(mktemp)
if [[ "$siguiendocsv" != "" ]];then
  echon "\$siguiendocsv ${siguiendocsv}. No es vacio"
  mapfile -t names < <(csvsql --tables t --query "SELECT nombre FROM t" $siguiendocsv | tail -n +2 );
  select name in "${names[@]}";do
    echon "name ${name}"
    if (( $REPLY == 0 ));then
      echon "saliendo";break;
    else
      urlcompany=$(csvsql --tables t --query "SELECT url FROM t where nombre LIKE '%${name}%'" $siguiendocsv | tail -n +2);
      echo $urlcompany;
      echo "$urlcompany" >>${listapeticiones};
      ex="source *pediractividad.sh \"${urlcompany}\" >>${logpediractividad2} 2>&1";
      echo "$ex" >>$d
    fi;
  done
  echon "ejecuto archivo ordenes auxiliar"
  bash "$d" >>${logpediractividad2} 2>&1;
  rm "$d";
else echon "Salgo. \$siguiendocsv esta vacio."
fi;
