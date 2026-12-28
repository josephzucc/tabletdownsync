echon () {
  export logobtenersig="${today}obtenersiguiendo.log"
  n=$(date +"%Y-%m-%d-%H-%M-%S");
  b="${n}: ";
  echo "${b}${1}" >>${logobtenersig} 2>&1;
}

echon "Buscamos el ultimo archivo de seguimiento linkedin";
logobtenersig="${today}obtenersiguiendo.log"
echon "logobtenersig ${logobtenersig}"
siguiendocsv=$(ls *siguiendo.csv | sort | tail -n 1 )
echon "siguiendocsv ${siguiendocsv}";
