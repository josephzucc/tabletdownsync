source "$functest";
d=$(mktemp);
while read -r file;do 
  basename "$file" >>$d;
done < <( sea1 pendien $ds | grep -v "INBOX" | tail -n +2 );
select file in $( sort -r $d );do 
  if (( $REPLY == 0 ));then echo "saliendo...";return 0;fi;
  b=$(sea1 "$file" $ds | tail -n +2);
  cat $b;
done;
rm $d
