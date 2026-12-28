echo "Ejecutar con source file.sh. Sino no funciona"
read -p "Busq ? " busq;
export exfileadd="find . -type f \\( -iname \"*\${busq}*.txt\" -o -iname \"*\${busq}*.json\" \\) -printf \"%f\\n\" 2>/dev/null";
export cant=$(eval "$exfileadd" | wc -l);
echo "Cantidad $cant";
if (( $cant == 1 ));then
  export fileadd=$(eval ${exfileadd});
  cat $fileadd | less -M;
fi
