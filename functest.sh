
echon () {
  n=$(date +"%Y-%m-%d-%H-%M-%S");
  if (( $# == 1 ));then
    b=$(basename -- "${BASH_SOURCE[0]}");b="${n}: ${b}: ";q=${#b};r=$(( 121-q ));
    t="${1}";
    while read -r line;do
      # u=${#line};
      line2=$(echo -e "$line" | expand -t 8);
      u=${#line2};
      if (( r < u ));then
        u2=u;
        while (( u2 > r ));do
          echo -e "${b}${line:0: ${r}}";line="${line: ${r}}";u2=$((u2-r));
        done;
      fi;
      echo -e "${b}${line}";
    done < <( echo -e "${t}" );
    #echo -e "${b}:${t}";
  fi;
}
echon "Leyendo functest.sh"

delhome () { if (( $# > 0 ));then echo "$1" | sed "s/\/data\/data\/com.termux\/files\/home\///g";elif [[ ! -t 0 ]];then txt=$(cat);echo "$txt" | sed "s/\/data\/data\/com.termux\/files\/home\///g";fi;}
echon "variable \$functest"
[[ "$functest" == "" ]] && echo "functest verif" && export functest=$(realpath -- "${BASH_SOURCE[0]}") && echo "functest;${functest}" >>${histvar} && echo -e "\tfunctest\t\t$(delhome $functest)" || echon "functest ${functest}";

echon "function sea1"
sea1 () { local opt;OPTIND=1;while getopts "h" opt; do case "$opt" in h) getv="a_value=$OPTARG";echo -e "help sea1\nBusca Archivos en .\nTermino1: texto a buscar\nTermino2 (opcional): Carpeta a buscar";return 0;;esac;done;shift "$((OPTIND - 1))";case $# in 1) busq=${1};base=".";; 2) busq=${1};base=${2};;esac;ex="find ${base} -type f -iname \"*${busq}*\" 2>/dev/null | sort -r ";echo "command: $ex";eval "$ex"; }

dest1 () { gn;if (( $# == 1 ));then d="${now}${1}";else d="${now}log.log";fi; }
seemasters () { find $ds -type f -iname "*maestro*" -printf "%f\n" 2>/dev/null | grep -v -i -E "(pedir|A4)" | sort -r;  }
seemasters2 () { find $ds -type f -iname "*maestro*" 2>/dev/null | grep -v -i -E "(pedir|A4)" | sort -r;  }
cr () { now=$(date +"%Y-%m-%d-%H-%M-%S");d="${now}text.txt";if (( $# > 0 ));then d="${now}${1}.txt";fi;nano "$d"; }
lsi () { shopt -s nocaseglob;find . -maxdepth 1 -type f -iname "*${1}*.*" 2>/dev/null | sort -r;shopt -u nocaseglob; }
openurl () { if (( $# == 1 ));then am start -a android.intent.action.VIEW -d "${1}";else echo "No has especificado url";fi; }
enviow () ( if (( $# == 2 ));then nro=${1};text="${2}";text2=$(python3 -c "import urllib.parse, sys; print(urllib.parse.quote(sys.stdin.read()))" < ${text});url="https://wa.me/${nro}?text=${text2}";am start -a android.intent.action.VIEW -d "${url}";else echo "No ha especificado nro y texto";fi; )
dpwait () { if (( $# == 2 ));then ( m=${1};ejemp="${2}";if (( $# == 3 ));then cuenta="${3}";else cuenta="todas";fi;t=$((m*60));sig=$(date -d +${m}minutes +"%Y-%m-%d-%H-%M");echo "Pedir ${ejemp} en ${sig}";sleep $t;wait;dp ${ejemp} ${cuenta};termux-dialog confirm -t "PEDIR $ejemp" -i "${ejemp} pedido"; ) & fi }
fd () { if (( $# > 0 ));then l=" | head -n ${1}";busq="*${2}*";else l="";busq="*";fi;ex="find . -maxdepth 1 -type f -iname \"${busq}\" 2>/dev/null | sort -r${l}";eval "$ex"; }
fdt () { gn;if (( $# > 0 ));then l=" | head -n ${1}";busq="${today}*${2}*";else l="";busq="${today}*";fi;ex="find . -maxdepth 1 -type f -iname \"${busq}\" 2>/dev/null | sort -r${l}";eval "$ex"; }
ff () { if (( $# > 0 ));then l=" | head -n ${1}";busq="*${2}";else l="";busq="*.*";fi;ex="find . -maxdepth 1 -type f -iname \"${busq}\" 2>/dev/null | sort -r${l}";eval "$ex"; }
od () {
  busq="";l="";
  if (( $# > 0 ));then
    #echo $#;
    case $# in 1) busq="*";l="";; 2) busq="*${2}*";l="";; 3) echo $#;busq="*${2}*";l=" | head -n ${3}";;esac;
    days=${1};
  else
    l="";days=0;busq="*";
  fi;
  i=0;
  while (( i <= days ));do
    fecha=$(date -d -${i}days +"%Y-%m-%d");busq2="${fecha}${busq}";
    ex="find . -maxdepth 1 -type d -iname \"${busq2}\" -printf '%f\n' 2>/dev/null | sort -r${l}";echo -e "\n${busq2}";eval "$ex";
    i=$((i+1));
  done;
 }

of () {
  if (( $# > 0 ));then
    days=${1};
    case $# in 1) busq="*";l="";; 2) l="";busq="*${2}";; 3) l=" | head -n ${3}";busq="*${2}";;esac;
  else
    l="";days=0;busq="*.*";
  fi;
  i=0;
  while ((i <= days ));do
    fecha=$(date -d -${i}days +"%Y-%m-%d");busq2="${fecha}${busq}";
    ex="find . -maxdepth 1 -type f -iname \"${busq2}\" -printf '%f\n' 2>/dev/null | sort -r${l}";echo -e "\n${busq2}";eval "$ex";
    i=$((i+1));
  done;
}

of2 () { if (( $# > 0 ));then days=${1};case $# in 1) busq="*";l="";; 2) l="";busq="*${2}";; 3) l=" | head -n ${3}";busq="*${2}";;esac;                        else                                                                                                                       l="";days=0;busq="*.*";                                                                                                fi;                                                                                                                      i=0;                                                                                                                     while ((i <= days ));do                                                                                                    fecha=$(date -d -${i}days +"%Y-%m-%d");busq2="${fecha}${busq}";ex="find . -type f -iname \"${busq2}\" -printf '%f\n' 2>/dev/null | sort -r${l}";echo -e "\n${busq2}";eval "$ex";i=$((i+1));done; }

echon "function checkpend"
checkpend () { b () { while read -r file;do c1=$(basename $file);c2=$(basename $(dirname $file));echo "$c1 (${c2})";done  };find $ds -type f -iname "*pendiente*.txt" 2>/dev/null | b | sort; }
checkpend2 () { b () { while read -r file;do c1=$(basename $file);echo "$c1";done };find $ds -type f -iname "*pendiente*.txt" 2>/dev/null | b | sort; }
seesome () { if (( $# > 0 ));then d=$(mktemp);while read -r file;do echo "echo -e \"\\n\\n\\n=====================\\n$file\";less -M \"$file\";" >>$d;done < <(find . -maxdepth 1 -type f -iname "*${1}*" 2>/dev/null | sort -r );bash "$d";rm $d;fi  }

init () {
  echon "ejecutando functest init";
  export now=$(date +"%Y-%m-%d-%H-%M-%S");
  export today=$(date +"%Y-%m-%d");
  echon "now\t\t${now}"
  echon "today\t\t${today}"
  export base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  export shar="/data/data/com.termux/files/home/storage/shared/";
  echon "base\t\t$(delhome ${ds})"
  echon "shar\t\t$(delhome $ds)";

  if [[ "$ebib" != "" ]];then echon "\tebib\t\t\tEstablecido desde $(basename ${histvar})";
  elif [[ "$ds" != "" ]] then
    echon "Buscando ebib.py en 2 niveles desde ${ds}"
    export ebib=$(find $ds -maxdepth 2 -type f -iname "ebib.py" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1);
    export ebibf=$(dirname "$ebib");
    echo "ebib;${ebib}" >>${histvar};
    echo "ebibf;${ebibf}" >>${histvar};
    echon "\tebib\t\t\t$(basename ${ebib})";
  else echon "\tshar vacio.\t\t\tNo puedo establecer ebib";
  fi;
  if [[ "$mailapp" != "" ]];then echon "\tmailapp\t\t\tEstablecido desde $(basename ${histvar})";
  elif [[ "$ds" != "" ]] then
    echon "Buscando correo.py en 1 nivel desde ${ds}"
    export mailapp=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1);
    echo "mailapp;${mailapp}" >>${histvar};
    echon "\tmailapp\t\t\t$(basename ${mailapp})";
  else echon "\tshar vacio.\t\t\tNo puedo establecer mailapp\n";
  fi;

  if [[ "$fbapp" != "" ]];then echon "\tfbapp\t\t\tEstablecido desde $(basename ${histvar})";
  elif [[ "$ds" != "" ]] then
    echon "Buscando fb.py en 2 niveles desde ${ds}"
    export fbapp=$(find $ds -maxdepth 2 -type f -iname "fb.py" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1);
    echo "fbapp;${fbapp}" >>${histvar};
    echon "\tfbapp\t\t\t$(basename ${fbapp})";
  else echon "\tshar vacio.\t\t\tNo puedo establecer fbapp\n";
  fi;

  if [[ "$carruselapp" != "" ]];then echon "\tcarruselapp\t\t\tEstablecido desde $(basename ${histvar})";
  elif [[ "$ds" != "" ]] then
    echon "Buscando carrusel.py en 2 niveles desde ${ds}"
    export carruselapp=$(find $ds -maxdepth 2 -type f -iname "carrusel.py" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1);
    echo "carruselapp;${carruselapp}" >>${histvar};
    echon "\tcarruselapp\t\t\t$(basename ${carruselapp})";
  else echon "\tshar vacio.\t\t\tNo puedo establecer carruselapp\n";
  fi;

  export fbda="/data/data/com.termux/files/home/fb_datos";
  echon "fbda\t\t$(delhome $fbda)";
  export fbdi="/data/data/com.termux/files/home/storage/shared/Download/FBVigia/diagnosticos/"
  echon "fbdi\t\t$(delhome $fbdi)";
  export mesa=$(date +"%Y-%m");
  export mess=$(date -d +30days +"%Y-%m");
  echon "mesa\t\t$(delhome $mesa)"
  echon "mess\t\t$(delhome $mess)";

  if [[ "$gastosm" != "" ]];then echon "\tgastosm\t\t\tEstablecido desde $(basename ${histvar})";
  elif [[ "$ds" != "" ]] then
    echon "Buscando ${mesa}*gastos.txt en 1 nivel desde ${ds}"
    export gastosm=$(find $ds -maxdepth 1 -type f -iname "${mesa}*gastos.txt" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1);
    if [[ "$gastosm" != "" ]];then
      echo "gastosm;${gastosm}" >>${histvar};
      echon "\tgastosm\t\t\t$(basename ${gastosm})";
    else echon "No se ha encontrado gastosm ${mesa}*gastos.tx";
    fi;
  else echon "\tshar vacio.\t\t\tNo puedo establecer gastosm\n";
  fi;
  if [[ "$gastoss" != "" ]];then echon "\tgastoss\t\t\tEstablecido desde $(basename ${histvar})";
  elif [[ "$ds" != "" ]] then
    echon "Buscando ${mess}*gastos.txt en 1 nivel desde ${ds}"
    export gastoss=$(find $ds -maxdepth 1 -type f -iname "${mess}*gastos.txt" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1);
    echon "${gastoss}"
    if [[ "$gastoss" != "" ]];then
      echo "gastoss;${gastoss}" >>${histvar};
      echon "\tgastoss\t\t\t$(basename ${gastoss})";
    else echon "No se ha encontrado gastoss ${mess}*gastos.tx";
    fi;
  else echon "\tshar vacio.\t\t\tNo puedo establecer gastoss\n";
  fi;
  checksh="${ds}/2026-11-05-14-08-11checkmail.sh";
  echon "$checksh ${checksh}"
}

echon "function agastosm"
agastosm () {
  mesa=$(date +"%Y-%m");echo "$mesa $mess";export gastosm=$(find $ds -maxdepth 1 -type f -iname "${mesa}*gastos.txt" 2>/dev/null | sort | tail -n 1 );echo -e "gastosm ${gastosm}\ngastoss ${gastoss}"; 
}

gn () { getNow; }

getNow () {
  export now=$(date +"%Y-%m-%d-%H-%M-%S");
  base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  echon "Variable \$now establecida en ${now}";
  echon "Variable \$ds establecida en ${ds}";
  if [[ "$ebib" == "" ]];then
    echon "Buscando ebib.py en 2 niveles desde ${base}"
    export ebib=$(find ${base} -maxdepth 2 -type f -iname "ebib.py" | grep -v "MEGA" | tail -n 1);
    echon "Variable \$ebib establecida en ${ebib}";
  fi;
  if [[ "$mailapp" == "" ]];then
    echon "Buscando correo.py en 1 niveles desde ${ds}"
    export mailapp=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1 );
    echon "Variable \$mailapp establecida en ${mailapp}";
  fi;
  if [[ "$carruselapp" == "" ]];then
    echon "Buscando carrusel.py en 1 niveles desde ${base}"
    export carruselapp=$(find ${base} -maxdepth 1 -type f -iname "carrusel.py" 2>/dev/null | grep -v "MEGA" | head -n 1 );
    echon "Variable \$carruselapp establecida en ${carruselapp}";
  fi;
 }

getn () {
  getNow >/dev/null;
  getToday >/dev/null;
}

echon "function getToday"
getToday () {
  export today=$(date +"%Y-%m-%d");
  echon "Variable \$today establecida en ${today}";
  base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  echon "Variable \$ds establecida en ${ds}";
  if [[ "$ebib" == "" ]];then
    echon "Buscando ebib.py en 2 niveles desde ${base}"
    export ebib=$(find ${base} -maxdepth 2 -type f -iname "ebib.py" | grep -v "MEGA" | tail -n 1);
    echon "Variable \$ebib establecida en ${ebib}";
  fi;
  if [[ "$mailapp" == "" ]];then
    echon "Buscando correo.py en 1 nivel desde ${ds}"
    export mailapp=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1 );
    echon "Variable \$mailapp establecida en ${mailapp}";
  fi;
  if [[ "$carruselapp" == "" ]];then
    echon "Buscando carrusel.py en 1 nivel desde ${ds}"
    export carruselapp=$(find ${ds} -maxdepth 1 -type f -iname "carrusel.py" 2>/dev/null | grep -v "MEGA" | head -n 1 );
    echon "Variable \$carruselapp establecida en ${carruselapp}";
  fi;
 }

getTom () {
  if (( $# > 0 ));then i=${1};else i=1;fi;tom=$(date -d +${i}days +"%Y-%m-%d"); 
}
getYes () { if (( $# > 0 ));then i=${1};else i=1;fi;yes=$(date -d -${i}days +"%Y-%m-%d"); }

gd () {
  out="/dev/stdout";
  if (( $# == 1 ));then case ${1} in "s") out="/dev/null";;esac;fi;
  logfcha2 >$out;
  init >${out};
}

echon "function checkmail"
checkmail () {
  #source "$functest";
  gn;
  if (( $# > 0 ));then imail=${1};fi;
  stop="${today}mailstop.txt";stopf=$(pwd);
  echon "Si deseas parar";
  echon "crea archivo ${stop} en";
  echon "${stopf}";
  todas="yahoo gmx consdigg busqp rbrtmichun josech jjzu12 ciberseguridadconsultor ciberseguridadmadridnorte govsif2";
  a=$(pwd);b=$(dirname "$mailapp");cd "$b";
  case $imail in
    "" | 1) cuentas=" gmx ";export imail=2;; 2) cuentas=" gmx yahoo ";export imail=3;;
    3) cuentas=" ${todas} ";export imail=1;;
  esac;
  ex="python3 ${mailapp} -acc ${cuentas} -solo-nuevos -ver";eval "$ex";cd "$a";
}

echon "function m"
m () { while read -r file;do cat "$file" | more;rm $file;done; }
echon "function lastmail"
lastmail () { ls ${today}*correos.txt | sort | tail -n 1 | m; }
echon "function chkm"
chkm () { if (( $# > 0 ));then type=${1};else type=1;fi;gn;d="${now}correos.txt";checkmail ${type} >>${d};lastmail; }

echon "function mailg"
mailg () {
  local qty=10;
  #init;
  ds="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  correopy=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1);
  if (( $# > 0 ));then qty=${1};fi;
  clear;python3 ${mailapp} -acc gmx -last $qty -ver-lista;
 }

mailgetid () {
  # bash mailgetid -a g -b ${id}	 : cuenta gmx busca ${id} con ver
  # bash mailgetid -a gy -b ${id} -d tpd : cuentas gmx y yahoo busca ${id} con ver-txt, ver-pdf y descargar
  #                                        ver-pdf -cabecera y descargar -adjuntos -si-existe sobrescribir
  #!/usr/bin/env bash

while getopts ":a:d:b:" opt; do case "$opt" in a) a_value=$OPTARG ;;
    d) d_value=$OPTARG ;;
    b) b_value=$OPTARG ;;
    :)
      printf 'Option -%s requires a value\n' "$OPTARG" >&2
      exit 2
      ;;
    \?)
      printf 'Unknown option: -%s\n' "$OPTARG" >&2
      exit 2
      ;;
  esac
done

printf 'a = %s\nd = %s\nb = %s\n' "$a_value" "$d_value" "$b_value";
a_value="";d_value="";b_value="";

}

echon "function mailgtxt"
mailgtxt () {
  if (( $# == 1 ));then
    id=${1};
    init >/dev/null;
    python3 $mailapp -acc gmx -ver-txt ${id} -ds -aqui;
  elif [[ ! -t 0 ]]; then
    init >/dev/null;
    id=$(cat); # Suponemos que en cat habra 1 solo id, no varios
    python3 $mailapp -acc gmx -ver-txt ${id} -ds -aqui;
  else echo "Sin id";
  fi;
}

mailgy () { local qty=10;init;base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";correopy=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1);if (( $# > 0 ));then qty=${1};fi;clear;python3 ${correopy} -acc gmx yahoo -last $qty -ver-lista; }
mailall () { local qty=10;init;base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";correopy=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1);if (( $# > 0 ));then qty=${1};fi;clear;python3 ${correopy} -acc todas -last $qty -ver-lista; }
mailch () { local qty=10;init;acc="josech";base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";correopy=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1);if (( $# > 0 ));then qty=${1};fi;clear;python3 ${correopy} -acc ${acc} -last $qty -ver-lista; }
mailpi () { local qty=10;init;acc="busqp";base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";correopy=$(find $ds -maxdepth 1 -type f -iname "correo.py" 2>/dev/null | grep -v "MEGA" | head -n 1);if (( $# > 0 ));then qty=${1};fi;clear;python3 ${correopy} -acc ${acc} -last $qty -ver-lista; }

logfcha2 () {
  log="";
  export now=$(date +"%Y-%m-%d-%H-%M-%S");
  export today=$(date +"%Y-%m-%d");
  base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  echon "Variable \$now establecida en ${now}"
  echon "Variable \$today establecida en ${today}"
  echon "Variable \$ds establecida en ${ds}";
  ayer=0;
  echon "Actualizacion fecha logcambios";actual=$(pwd);
  echon "Folder actual ${actual}";
  busq="logcambios";findfile="";
  while [[ "$findfile" == "" ]];do
    fecha=$(date -d -${ayer}days +"%Y-%m-%d");
    echon "Buscando ${busq} en ${fecha}";
    findfile=$(find $ds -maxdepth 1 -type f -iname "${fecha}*${busq}*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
    if [[ "$findfile" == "" ]];then
      echon "No encontrado ${busq} en ${fecha}....";
    else
      export log="${findfile}"
      echon "\$findfile ${findfile}"
      folder=$(dirname ${findfile});findfile=$(basename ${findfile});
      echon "Encontrado ${busq} en ${fecha}"
      echon "Cambio Fecha de ${findfile} a ${today}${findfile:10}";
      if [[ "${findfile:0:10}" != "${today}" ]];then
        echon "cambiar \"${findfile:0:10}\" \"${today}\""
        cd ${folder};mv ${findfile} ${today}${findfile:10};cd ${actual};
        export log=$(echo ${log} | sed "s/${findfile}/${today}${findfile:10}/g" );
      else echon "logcambios ya es actual";
      fi;
      break;
    fi;
    ayer=$(( ayer + 1 ));
  done;
}

echon "ejecuto logfcha2"
logfcha2;

echon "function logfcha"
logfcha () {
  getNow;getToday;clear;ayer=0;
  echon "Actualizacion fecha logcambios";actual=$(pwd);
  log="";
  echon "Folder actual ${actual}";
  base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  busq="logcambios";findfile="";
  while [[ "$findfile" == "" ]];do
    fecha=$(date -d -${ayer}days +"%Y-%m-%d");
    echon "Buscando ${busq} en ${fecha}";
    findfile=$(find $ds -maxdepth 1 -type f -iname "${fecha}*${busq}*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
    if [[ "$findfile" == "" ]];then
      echon "No encontrado ${busq} en ${fecha}....";
    else
      export log="${findfile}";echo "\$findfile ${findfile}";
      folder=$(dirname ${findfile});
      findfile=$(basename ${findfile});
      echon "Encontrado ${busq} en ${fecha}"
      echon "Cambio Fecha de ${findfile} a ${today}${findfile:10}";
      if [[ "${findfile:0:10}" != "${today}" ]];then
        echon "cambiar \"${findfile:0:10}\" \"${today}\""
        cd ${folder};mv ${findfile} ${today}${findfile:10};cd ${actual};
        export log=$(echo ${log} | sed "s/${findfile}/${today}${findfile:10}/g" );
      else echon "logcambios ya es actual";fi;
      break;
    fi;
    ayer=$(( ayer + 1 ));
  done;
}

ahoy () {
  gd;
  clear;
  echo -e "Cambiar Archivo hoy - (R) Jose Zuccoli";
  read -p "Termino ? " busq;
  logcambios=$(find ${base} -maxdepth 1 -type f -iname "*logcambios*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
  echo "Logcambios: ${logcambios}";
  lista1="${now}lista1.txt";
  i=1;
  while read -r file;do i=$(printf "%02d" ${i});echo "${i}. ${file:2}" >>${lista1};i=$(( i + 1 ));done < <(find . -maxdepth 1 -type f -iname "*${busq}*" 2>/dev/null | grep -v "MEGA" | sort -r );
  cat ${lista1};
  read -p "Numero ? " nro;
  nro=$( printf "%02d" ${nro} );
  file=$(cat ${lista1} | grep "^${nro}.");
  file=${file:4};
  file2="${today}${file:10}";
  echo "${now}:mv $file $file2" >>${logcambios};
  cat ${logcambios} | tail -n 1;
  mv -- $file $file2;
  rm $lista1;
}

choy () {
  d=1;
  today=$(date +"%Y-%m-%d");now=$(date +"%Y-%m-%d-%H-%M-%S");
  echo "$today $now";
  base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  echo -e "Cambiar Carpeta hoy - (R) Jose Zuccoli";
  case $# in
    1) busq="${1}";;
    0) read -p "Termino ? " busq;;
  esac
  logcambios=$(find ${base} -maxdepth 1 -type f -iname "*logcambios*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
  echo "Logcambios: ${logcambios}";
  lista1="${now}lista1.txt"; rm -- "$lista1" 2>/dev/null;
  i=1;
  echo "Busqueda ${busq}";
  while read -r file;do i=$(printf "%02d" ${i});echo "${i}. ${file:2}" >>${lista1};
    i=$(( i + 1 ));done < <(find . -maxdepth 1 -type d -iname "*${busq}*" 2>/dev/null | grep -v "MEGA" | sort -r );
  if (( i == 2 ));then nro=1;
  else cat ${lista1};read -p "Numero ? " nro;
  fi
  nro=$( printf "%02d" ${nro} );
  file=$(cat ${lista1} | grep "^${nro}.");
  file=${file:4};
  file2="${today}${file:10}";
  echo "${now}:mv $file $file2" >>${logcambios};
  cat ${logcambios} | tail -n 1;
  mv -- $file $file2;
  rm $lista1;
}

echon "function cact"
cact () {
  #!/usr/bin/env bash
  # -d 1:		Nivel 1 de busqueda ( solo aqui )
  # -a a:		Sin nivel de busqueda (todo)
  # -p "texto"		Elejimos solo las carpetas indicadas en texto.
  #			Si da como resultad solo 1 carpeta, cambiamos automaticamente a esa.
  getNow;
  getToday;
  echon "$now $today";
  maxdepth="-maxdepth 1";
  busq="${today}"
  while getopts ":d:p" opt; do
    case "$opt" in
      d) dval="$OPTARG";case $dval in [0-9]) maxdepth="-maxdepth ${dval}";; "a") maxdepth="";;esac;;
      p) pval="$OPTARG";busq="${busq}*${pval}*";;
    esac;
  done;
  case $# in
    1) busq="${busq}*${1}";;
  esac
  cacthist="${ds}/${today}cacthist.txt";
  [[ -f "$cacthist" ]] && ( echon "Creo historico cact $(basename ${cacthist})..." ) || echon "Historico acact existe $(basename ${cacthist})...";
  base="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync/";
  echon "Carpeta Actual Hoy - (R) Jose Zuccoli";
  echon "Busco logcambios en nivel 1 de ${ds}"
  export logcambios=$(find ${base} -maxdepth 1 -maxdepth 1 -type f -iname "*logcambios*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
  echon "Logcambios: $(basename ${logcambios})";
  rm -- "*lista1.txt" 2>/dev/null;lista="${now}lista1.txt";i=1;
  echon "Busco cantidad en ${maxdepth} de $(pwd)"
  cant=$(find . ${maxdepth} -type d -iname "${busq}*" 2>/dev/null | grep -v "MEGA" | wc -l);
  case $cant in
  1)
     echon "Busco carpeta \"${busq}*\" en ${maxdepth} de $(pwd)"
     c=$(find . ${maxdepth} -type d -iname "${busq}*" 2>/dev/null | grep -v "MEGA");
     echon "Solo existe 1 carpeta ${busq}. Cambio a ella ${c:2}";
     cd "${c:2}";
     # Agrego a historico
     gn;echo "${now};${busq};${c:2}" >>${cacthist};
     ;;
  0) echon "No existen carpetas Actuales ${busq}";;
  *)
    echon "Busco carpeta \"${busq}*\" en 1 nivel de $(pwd)"
    while read -r file;do
      j=$(printf "%02d" ${i});echo "${j}. ${file:2}" >>${lista};i=$(( i + 1 ));
    done < <(find . -maxdepth 1 -type d -iname "${busq}*" 2>/dev/null | grep -v "MEGA" | sort -r );
    cat "${lista}";
    read -p "Numero ? " nro;
    # si escribe 0 (cero) salimos
    if (( nro != 0 ));then
      nro2=$( printf "%02d" ${nro} );file=$(cat ${lista} | grep "^${nro2}\.");file=${file:4};
      # Agrego a historico
      gn;echo "${now};${busq};${file}" >>${cacthist};
      echo "${now}:cd $file" >>${logcambios};
      cat ${logcambios} | tail -n 1;
      rm -- "${lista}";
      cd -- "$file";
    else echo "Saliendo sin eleccion...";
    fi;
    ;;
  esac;
}

cyes () {
if (( $# > 0 ));then
  getYes ${1};fecha=$yes;echo "Elijo el dia $fecha";
else
  getYes 1;fecha=$yes;echo "Elijo el dia de ayer $fecha";
fi;
cant=$( find . -maxdepth 1 -type d -iname "${fecha}*" 2>/dev/null | wc -l );
if (( cant == 1 ));then
  folder=$( find . -maxdepth 1 -type d -iname "${fecha}*" 2>/dev/null | head -n 1 );
  cd "$folder";
else
  echo "Listo las carpetas y permito elejir";i=1;d=$(mktemp);
  while read -r folder;do
    j=$(printf "%02d" ${i});echo "${j}. ${folder:2}" >>${d};i=$(( i + 1 ));
  done < <(find . -maxdepth 1 -type d -iname "${fecha}*" 2>/dev/null);
  cat "$d";
  read -p "Numero ? " nro;
  if (( nro != 0 ));then
    nro2=$( printf "%02d" ${nro} );folder=$(cat ${d} | grep "^${nro2}\.");folder=${folder:4};
    cd -- "$folder";
  else echo "Saliendo sin eleccion...";
  fi
fi;
}

cyes2 ()
{
if (( $# > 0 ));then
  busq="${1}";
  i=0;
  fecha=$(date -d -${i}days +"%Y-%m-%d");
  echo -n "Busco carpeta ${fecha}*${busq} ...";
  while (( $(find . -maxdepth 1 -type d -iname "${fecha}*${busq}*" 2>/dev/null | wc -l ) == 0 ));do
    echo "No encontrado";
    i=$((i+1));
    fecha=$(date -d -${i}days +"%Y-%m-%d");
    echo -n "Busco carpeta ${fecha}*${busq} ...";
  done
  folder=$(find . -maxdepth 1 -type d -iname "${fecha}*${busq}*" -printf "%f\n" 2>/dev/null);
  echo "Encontrado $folder en \$d";
  d=${folder};
else echo "No existe carpeta elejida";
fi;
}

readflags () {
#!/usr/bin/env bash

while getopts ":d:e:" opt; do
  case "$opt" in
    d) d_value=$OPTARG ;;
    e) e_value=$OPTARG ;;
    :)
      printf 'Option -%s requires a value\n' "$OPTARG" >&2
      exit 2
      ;;
    \?)
      printf 'Unknown option: -%s\n' "$OPTARG" >&2
      exit 2
      ;;
  esac
done

printf 'd = %s\ne = %s\n' "$d_value" "$e_value"
}

confebiblio () { nano /data/data/com.termux/files/home/.config/ebib/cuentas.json; }

echon "function cambIndTareas"
cambIndTareas () { hoy=$(date +"%Y-%m-%d");
file=$(find . -type f -iname "${hoy}tareasgenera*" 2>/dev/null | grep -v "MEGA" | sort -r | head -n 1);
echo "Encontrado $file";
i1=0;i2=0;i3=0;i4=0;
cat $file | while read -r line;
do ind=1;ptos=0;t=${#line};i=0;
while (( i < t ));
do 
 case ${line: ${i}:1} in [0-9]) ptos=$ptos;; .) ptos=$(( ptos + 1 ));; " ") break ;; *) ind=0;;esac;
 i=$(( i + 1 )) ;
done ;
if (( ind == 1 ));then
 case $ptos in
  1) i2=0;i3=0;i4=0;i1=$(( i1 + 1 ));echo "${i1}.${line:${i}}";; 
  2) i3=0;i4=0;i2=$(( i2 + 1 )); echo "${i1}.${i2}.${line:${i}}";; 
  3) i4=0;i3=$(( i3 + 1 ));echo "${i1}.${i2}.${i3}.${line:${i}}";; 
  4) i4=$(( i4 + 1 ));echo "${i1}.${i2}.${i3}.${i4}.${line:${i}}" ;
 esac;
else echo "$line";fi;done;
}

echon "function lastFiles"
lastFiles () {
getNow;getToday;
read -p "Dias Antes (0=ninguno) ? " dias;clear;echo -e "Dias ${dias}";d=0;while (( d <= dias ));do ahora=$(date +"%Y-%m-%d-%H-%M-%S");destino1="${ahora}destino1.txt";fecha=$(date -d -${d}days +"%Y-%m-%d");
echo -e "Buscando archivos en $fecha";while read -r line;do file=$(basename ${line});folder=$(dirname ${line});folder2=$(basename ${folder});echo -e "$file ($folder2)" >>${destino1};done < <(find . -type f -iname "${fecha}*" 2>/dev/null | grep -v "MEGA" | sort -r);cat $destino1 2>/dev/null | sort -r;rm ${destino1} 2>/dev/null;d=$(( d + 1 ));done; 
}

aarchhoy () { 
getNow;getToday;
hoy=$(date +"%Y-%m-%d");
ahora=$(date +"%Y-%m-%d-%H-%M-%S");
dest1="${ahora}lista1.csv";
dest1=$(echo $dest1 | sed 's/-//g' );
dest11=$(echo $dest1 | sed 's/\.csv//g' );
basefolder="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync";
logcambios=$(find $ds -type f -iname "${hoy}*logcambios*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
logcambiosf=$(basename "$logcambios");
echo -e "Abrir archivos txt Hoy - (R) Jose Zuccoli";
echo -e "Lista:	${dest1}
ds	${ds}
logcambios	${logcambiosf}"
i=1;
histTerminos=$(find $ds -type f -iname "*histTerm.txt" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );
term="";texto=""
if [[ "$histTerminos" != "" ]];then 
  term=$(cat ${histTerminos} | tail -n 1 );
  term=${term:36}
  histTerminosf=$(basename "${histTerminos}")
  echo "Obteniendo de ${histTerminosf} Ultimo Termino: ${term}";
  texto=" [ENTER=${term}]";
fi
read -p "Termino${texto} ? " busq;
if [[ "${busq}" == "" && "${term}" != "" ]];then 
    echo -e "Seleccion por defecto
Utilizamos ${term} como busqueda"
    busq="${term}"
  else
    if [[ "$busq" != "" && "$histTerminos" == "" ]];then 
      echo "Creando terminos ${hoy}histTerm.txt";
      histTerminos="${hoy}histTerm.txt"
      echo "${ahora}:Termino buscado ${busq}" >>${histTerminos}
    fi
    if [[ "$busq" != "" && "$histTerminos" != "" ]];then
      echo "Agregando terminos ${hoy}histTerm.txt";
      echo "busq ${busq} histTerminos ${histTerminos}"
      echo "${ahora}:Termino buscado ${busq}" >>${histTerminos}
    fi
    if [[ "${busq}" == "" ]];then echo -e "Sin termino de busqueda";fi
fi
echo "Opcion;Archivo;ruta" >>${dest1};
while read -r file; do
  file2=$(basename ${file:2})
  echo "${i};${file2};${file:2}" >>${dest1};
  i=$((i+1));
done < <(find . -type f -iname "${hoy}*.txt" 2>/dev/null | grep -v "MEGA" | grep -v "debris" | sort -r );
echo;
csvsql -d ";" --query "SELECT Opcion,Archivo FROM '${dest11}' " ${dest1} | csvlook;
echo;
read -p "Nro ? " nro;
file=$(csvsql -d ';' --query "SELECT ruta FROM '${dest11}' WHERE Opcion = ${nro}" ${dest1} | tail -n 1 );
echo "${ahora}:nano ${file}" >>${logcambios};
nano ${file};
rm ${dest1}; }

marchhoy () { 
getNow;getToday;
hoy=$(date +"%Y-%m-%d");
ahora=$(date +"%Y-%m-%d-%H-%M-%S");
dest1="${ahora}lista1.csv";
dest1=$(echo $dest1 | sed 's/-//g' );
dest11=$(echo $dest1 | sed 's/\.csv//g' );
basefolder="/data/data/com.termux/files/home/storage/shared/Download/DownloadSync";
logcambios=$(find $ds -type f -iname "${hoy}*logcambios*" | grep -v "MEGA" );
echo -e "Abrir archivos txt Hoy - (R) Jose Zuccoli";
i=1;
read -p "Termino ? " busq;
echo "Opcion;Archivo" >>${dest1};
while read -r file; do
  echo "${i};${file:2}" >>${dest1};
  i=$((i+1));
done < <(find . -type f -iname "${hoy}*.txt" 2>/dev/null | grep -v "MEGA" | grep -v "debris" | sort -r );
if (( i > 1 )); then
echo;
csvsql -d ";" --query "SELECT * FROM '${dest11}' " ${dest1} | csvlook;
echo;
read -p "Nro ? " nro;
file=$(csvsql -d ';' --query "SELECT Archivo FROM '${dest11}' WHERE Opcion = ${nro}" ${dest1} | sed 's/Archivo//g' );
echo "${ahora}:nano ${file}" >>${logcambios};
cat ${file};
else echo "No existen archivos del dia de hoy"
fi;
rm ${dest1}; }

busqCarpInfoj () {
read -p "Termino ? " busq;
echo "Buscando $busq"
echo "Folder actual $(pwd)"
find . -maxdepth 1 -type f -iname "*${busq}*" 2>/dev/null | grep -v "MEGA";
i=0;enlace=0;enlace2="";
while read -r file;do cat $file | while read -r line;do if (( enlace == 0 ));then
find=$(echo "$line" | grep -i "Enlace:");
if [[ "$find" != "" ]];
then enlace=1;fi;i=$((i+1));
else am start -a android.intent.action.VIEW -d "${line}";
break;fi;done;
done < <(find . -maxdepth 1 -type f -iname "*${busq}*" 2>/dev/null | grep -v "MEGA" | sort );
}


infojobsBusq () {
busq="linkEmpleo.txt";local=$(find /data/data/com.termux/files/home/storage/shared/Download/DownloadSync -maxdepth 1 -type d -iname "*infojobsApp*" 2>/dev/null | grep -v "MEGA" | sort | tail -n 1 );cd -- "$local";fileInfojobsBusq=$(find . -type f -iname "*${busq}*" 2>/dev/null | sort | tail -n 1 );busqInf=$(cat $fileInfojobsBusq);python3 empinf.py buscar $busqInf
}

infojobsEdit () {
busq="linkEmpleo.txt";local=$(find /data/data/com.termux/files/home/storage/shared/Download/DownloadSync -maxdepth 1 -type d -iname "*infojobsApp*" 2>/dev/null | sort | tail -n 1 );cd -- "$local";fileInfojobsBusq=$(find . -type f -iname "*${busq}*" 2>/dev/null | sort | tail -n 1 );nano ${fileInfojobsBusq};
}

infojobsChoose () {
busq="linkEmpleo.txt";local=$(find /data/data/com.termux/files/home/storage/shared/Download/DownloadSync -maxdepth 1 -type d -iname "*infojobsApp*" 2>/dev/null | sort | tail -n 1 );cd -- "$local";empleo=$(find . -type f -iname "*${busq}*" 2>/dev/null | sort | tail -n 1 );echo "Buscando opBusqEmpleo...";select f in $(find . -maxdepth 1 -type f -iname "*opBusqEmpleo*" 2>/dev/null );do if (( $REPLY == 0 ));then echo "Saliendo...";break;else echo "Elejido $f";cp -- "$f" ${empleo};fi;echo $f;done;
infojobsBusq
}

getMap () {
  echo "getMap - Buscar Ciudad en Mapa - (R) Jose Zuccoli";
  echo -e "Introduce Pueblo con ubicacion provincia y pais: Por ej La Adrada, Avila, Espana";
  if (( $# > 0 ));then busq="${1}";else busq="La Adrada, Avila";fi;
  echo "Busco ciudad/pueblo ${busq}";
  am start -a android.intent.action.VIEW -d "https://duckduckgo.com/?t=fpas&q=${busq}&iaxm=maps";
}

chscreen () {
f=${1};
txt=${2};

g=$(basename "$f");
w=${g:11:8}
g=$( echo ${g} | sed "s/Screenshot_//g" | sed "s/${w}_/${w}/g" );
h="${g:0:4}-${g:4:2}-${g:6:2}-${g:8:2}-${g:10:2}-${g:12:2}${txt}"
echo "$h"
}

echon "function wlog"
wlog () {

 if (( $# > 0 ));then
   gd s;
   txt=${1};
   echo "${now}:${txt}" >>${log};
 elif [[ ! -t 0 ]]; then
   txt=$(cat);
   gd s;
   if [[ $txt == *$'\n'* ]]; then
     echo -e "$txt" | while read -r line;do wlog "$line";done;
   else
     echo "${now}:${txt}" >>${log};
   fi;
 fi;
}

wolog () {
 if (( $# > 0 ));then txt="${1}";wlog "${txt}";echo "$txt";fi;
}

welog () {
 if (( $# > 0 ));then txt="${1}";wlog "${txt}";echo "$txt" | bash;fi;
}

dav () { txt="python3 $ebib -acc castillaleon -lista \"diarioavila\" -pedir;";echo $txt;echo $txt | bash; }
dre () { txt="python3 $ebib -acc todas -resumen;";echo $txt;echo $txt | bash; }
dp () { pedido="";cuentas="todas";if (( $# > 0 ));then pedido="${1}";if (( $# == 2 ));then cuentas="${2}";fi;txt="python3 $ebib -acc ${cuentas} -lista \"${pedido}\" -pedir;";echo "Pidiendo $txt";echo $txt | bash;else echo "No se ha especificado periodico";fi; }

se () {
busq="";if (( $# > 0 ));then busq="${1}";fi;paso=1;while (( paso < 3 ));do echo -e "*${busq}*.zip\n*${busq}*.html\n*man*${busq}*.txt\n*${busq}*man*.txt\n*${busq}*.xpi\n*${busq}*.py" | while read -r file;do case $paso in 1) find .. -maxdepth 1 -type f -iname "*${file}*" 2>/dev/null | grep -v "MEGA";; 2) find .. -maxdepth 1 -type f -iname "*${file}*" 2>/dev/null | grep -v "MEGA" | while read -r file; do mv "${file}" .;done;out=3;;esac;done;read -t 5 -p "paso [${paso}] 2=eje,3=fin ? " paso;if [[ "$paso" == "" ]];then paso=1;fi;echo;done;
busq="";if (( $# > 0 ));then busq="${1}";fi;paso=1;while (( paso < 3 ));do echo -e "*${busq}*.zip\n*${busq}*.html\n*man*${busq}*.txt\n*${busq}*man*.txt\n*${busq}*.xpi\n*${busq}*.py" | while read -r file;do case $paso in 1) find ../.. -maxdepth 1 -type f -iname "*${file}*" 2>/dev/null | grep -v "MEGA";; 2) find ../.. -maxdepth 1 -type f -iname "*${file}*" 2>/dev/null | grep -v "MEGA" | while read -r file; do mv "${file}" .;done;out=3;;esac;done;read -t 5 -p "paso [${paso}] 2=eje,3=fin ? " paso;if [[ "$paso" == "" ]];then paso=1;fi;echo;done; }
se2 () { busq="";if (( $# > 0 ));then busq="${1}";fi;paso=1;while (( paso < 3 ));do echo -e "*${busq}*.zip\n*${busq}*.html\n*man*${busq}*.txt\n*${busq}*man*.txt\n*${busq}*.xpi\n*${busq}*.py" | while read -r file;do case $paso in 1) find ../../.. -maxdepth 1 -type f -iname "*${file}*" 2>/dev/null | grep -v "MEGA";; 2) find ../../.. -maxdepth 1 -type f -iname "*${file}*" 2>/dev/null | grep -v "MEGA" | while read -r file;do mv "${file}" .;done;out=3;;esac;done;read -t 5 -p "paso [${paso}] 2=eje,3=fin ? " paso;if [[ "$paso" == "" ]];then paso=1;fi;echo;done; }

busqia () {

if (( $# > 0 ));
  then txt="$1";
  else txt="artificiall intelligence\ninteligencia artificial";
fi;
echo -e "Busco:\n${txt}";
gd s;
sp="";
t=114;
for ((r=0; r <= t; r++));do sp="${sp} ";done;
echo -e "$txt" | while read -r busq;do
  while read -r file;do
    file2=$(basename "$file" | cut -c 1-114);s=${#file2};s=$((114-s));file2="${file2}${sp:0: ${s}}";
    echo -ne "$file2"\\r;line="";
    while read -r line;do echo -e "\n${line}\n";sleep 30;done < <(cat $file | grep -i "${busq}");
    done < <(find ${base} -type f -iname "2026-*.txt" 2>/dev/null | grep -v "MEGA");
  done;
}

carr1 () {
  folder=$(pwd);
  init >/dev/null;
  python3 $carruselapp --folder ${folder} --background;
}

carrstop () { init >/dev/null;python3 $carruselapp --stop; }

echon "function form5"
form5 () {

#set -u;set -x;export PS4='+ ${BASH_SOURCE}:${LINENO}: ';set -e;

concepto="*********** RESTO ***********";
clear;
ingresos="${1}";
getNow >/dev/null;
totp=0;
d="${2}";

if [[ ! $1 =~ ^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$ ]]; then
    echo "Not a number" >&2; return 1;
fi

if [[ -z $d || $d == */* ]];then
  echo "Expected a filename without a path $d" >&2;return 1;
fi

if [[ ! -f "$d" ]];then
    echo "File not exists $d" >&2; return 1;
fi

r=$(echo $d | sed "s/\-//g" );
p=$(echo $r | sed "s/\.txt//g" );

q="${now}tmp1.txt";q=$(echo $q | sed "s/\-//g" );
cp -- "$d" "$r" || { echo "could not copy $d $r" >&2;return 1; }

# Ingreso el resto
tot=$(csvsql --query "SELECT SUM(IMPORTE) AS TOT FROM '${p}' ORDER BY IMPORTE DESC" ${r} | grep -v "TOT");
if [[ ! $tot =~ ^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$ ]]; then echo "tot is not a number" >&2;return 1;fi
importe=$(printf "%01.2f" $(echo "scale=2;(${ingresos}-${tot})" | bc ));
if [[ ! $importe =~ ^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$ ]]; then echo "importe is not a number" >&2;return 1;fi
echo "$concepto;$importe" >>${r};

tot=0;
csvsql --query "SELECT * FROM '${p}' ORDER BY IMPORTE DESC" ${r} >${q}
rm "$r" 2>/dev/null

s="${now}tmp2.txt";
s=$(echo $s | sed "s/\-//g" );
e=$(echo $s | sed "s/\.txt//g" );

while IFS="," read concepto importe;do
  if [[ "${concepto}" == "CONCEPTO" ]];then echo "CONCEPTO;IMPORTE;PORC;TOTP;TOT" >>${s};
  else
    porc=$(printf "%01.2f" $(echo "scale=2;(${importe}*100)/${ingresos}" | bc) );
    if [[ ! $porc =~ ^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$ ]]; then echo "porc is not a number" >&2;return 1;fi
    tot=$(printf "%01.2f" $(echo "scale=2;(${tot}+${importe})" | bc ));
    if [[ ! $tot =~ ^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$ ]]; then echo "tot is not a number" >&2;return 1;fi
    totp=$(printf "%01.2f" $(echo "scale=2;((${tot}*100)/${ingresos})" | bc) );
    if [[ ! $totp =~ ^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)$ ]]; then echo "totp is not a number" >&2;return 1;fi
    echo "$concepto;$importe;$porc;$totp;$tot" >>${s};
  fi;
done < <( cat ${q} );

# Show the header and first few records as csvkit parses them
csvlook --snifflimit 0 -d ',' $s | head

# Check for rows whose field count differs from the header
csvclean --length-mismatch $s >/dev/null
csvclean -d ';' --length-mismatch "$s" >/dev/null

# Inspect the reported physical lines (for example, around line 11)
nl -ba $s | sed -n '8,14p'

# Show the header names
csvcut -n $s

clear;echo -e "\n\n\n==================================================\n\n\nReporte generado el ${now}";
csvsql --snifflimit 0 -d ';' --query "SELECT * FROM '${e}' ORDER BY IMPORTE DESC" $s | csvlook -d ',';
rm "$t" 2>/dev/null;
rm "$q" 2>/dev/null;
rm "$s" 2>/dev/null;

}

tot () {
while read -r f;do echo $f;g=$(echo $f | sed "s/\-//g" );h=$(echo $g | sed "s/\.txt//g" );cp "$f" $g;csvsql --query " SELECT SUM(IMPORTE) FROM '${h}' " $g;rm $g;done < <(ls ${today}*gastos*.txt);
}

#to_epoch funcion auxiliar para restar o sumar fechas
to_epoch() { date -d "${1:0:10} ${1:11:2}:${1:14:2}:${1:17:2}" +%s; }
#to_epoch2 resta fechas d1="2026-10-19-16-05-04";d2="2026-10-19-15-57-29": devuelve cantidad de segundos
to_epoch2() { diff=$(( $(to_epoch "$2") - $(to_epoch "$1") ));(( diff < 0 )) && diff=$(( -diff ));echo $diff; }

echon "function busqsc"
busqsc () {
if (( $# > 1 ));then horai="${1}";texto="${2}";horaf="${1}";(( $# == 3 )) && horaf="${3}";fi;
oggi=$(date +"%Y%m%d");
while (( "10#${horai}" <= "10#${horaf}" ));do
  echo "Buscando ${oggi}_${horai}....";
  find $shar -type f -iname "*${oggi}_${horai}*" 2>/dev/null | grep -v "MEGA" | while read -r file;do
    d=$(chscreen "$file" "${texto}");
    echo "mv \"${file}\" $d";
    mv "$file" $d;
  done;
  horai=$((horai+1));
done
}

busqsc2 () {
if (( $# > 1 ));then horai="${1}";texto="${2}";horaf="${1}";(( $# >= 3 )) && day=${3};(( $# == 4 )) && horaf="${4}";fi;
while (( "10#${horai}" <= "10#${horaf}" ));do
  echo "Buscando ${day}_${horai}....";
  find $shar -type f -iname "*${day}_${horai}*" 2>/dev/null | grep -v "MEGA" | while read -r file;do
    d=$(chscreen "$file" "${texto}");
    echo "mv \"${file}\" $d";
    mv "$file" $d;
  done;
  horai=$((horai+1));
done
}

vertexto () {
read -p "Nombre manual (${m}) ? " file;
if [[ "$file" == "" ]];then file=${m};fi;
set -- "${file}";
if (( $# > 0 ));then 
  i=1;
  file=${1};
  out="";
  while [[ "$out" == "" ]];do j=$((j+30));cat ${file} | sed -n "${i},${j}p";i=$((i+30));read -p "out (${i}) [vacio] ? " out;done;
else echo "no se ha indicado archivo a abrir";
fi;
}

busqdiag () {
s="${ds}*search*.sh";
while read -r file;do
  b=$(basename "$file");
  c="${b}";
  text="${b}";
  search="2026";
  i=$(bash "${s}");
  echo "${i}";
  echo "${b}";
  #echo "${b: ${i} :15 }";
  b=$(echo ${b: ${i}:15} | sed "s/_//g");
  d="${b:0:4}-${b:4:2}-${b:6:2}-${b:8:2}-${b:10:2}-${b:12:2}${c:0: ${i}}${c: -5:5}";
  t="mv \"${file}\" \"${d}\"";
  #echo "${t}";
  eval "${t}";
done;
}

echon "functest.sh saliendo"
