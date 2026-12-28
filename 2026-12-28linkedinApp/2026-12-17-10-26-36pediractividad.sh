echon () { logpediractividad="${today}pediractividad.log";n=$(date +"%Y-%m-%d-%H-%M-%S");b="${n}: ";echo "${b}${1}" >>${logpediractividad} 2>&1; }

logpediractividad="${today}pediractividad.log"
echon "logpediractividad $logpediractividad";
ex1="python3 linkdApp.py actividad"
ex="${ex1} ${1}"
echon "$ex";
eval "$ex" >>${logpediractividad} 2>&1;
file=$(cat "${logpediractividad}" | tail -n 1 | sed "s/^CSV://g" | sed "s/^[[:space:]]*//g" | sed "s///g");
ex="python3 traducir.py \"$file\"";
echon "$ex";
eval "$ex" >>${logpediractividad} 2>&1;
