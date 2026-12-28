d=$(mktemp);while read -r file;do basename "$file";done < <(cat *.log | grep -v -E "(Permission denied|^Buscando|^$|No such file)" );cat $d | sort -r;rm $d
