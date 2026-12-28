ano=${today:0:4};
mes=${today:5:2}
dia="";
case $# in
1)
  mes=${1};
  ;;
2)
  mes=${1};
  ano=${2};
  ;;
3)
  mes=${1};
  ano=${2};
  dia=${3};
  ;;
esac
echo "Listar documentos IA Suiza por mes"
echo "Mes ${mes}";
echo "Ano ${ano}";
select file in $(bash *listardocs.sh | grep "^${ano}-${mes}-${dia}" | sort -r);do if (( $REPLY == 0 ));then break;else cat $file | less -M;fi;done
