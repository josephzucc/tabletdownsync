echo "terminos $#"
if (( $# == 0 ));then echo "Debe introducir un termino de busqueda de carpetas a comparar";return 1;fi;
difffind () {
  busq="${1}";echo "busq ${busq}";d1="";d2="";i=1;
  ex="find . -maxdepth 1 -type d -iname \"*${busq}*\" -printf \"%f\n\" 2>/dev/null | sort -r | head -n 2";
  echo "${ex}";
  while read -r file;do
    ex2="i${i}=\"$file\"";echo "${ex2}";eval "${ex2}";i=$((i+1));
  done < <( find . -maxdepth 1 -type d -iname "*${busq}*" -printf "%f\n" 2>/dev/null | sort -r | head -n 2 );
  ex3="diff -r ${i1} ${i2}";echo "${ex3}";eval "${ex3}";
};
ex="difffind ${1}";echo $ex;eval "$ex";
