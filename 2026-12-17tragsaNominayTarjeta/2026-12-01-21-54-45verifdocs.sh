d=$(mktemp);REPLY=1;while (( $REPLY != 0 ));do select file in $( ls 2026-*.txt | sort -r | head -n 20 );do echo "cat \"$file\" | less -M" >$d;break;done;bash $d;rm $d;d=$(mktemp);done;rm $d 
