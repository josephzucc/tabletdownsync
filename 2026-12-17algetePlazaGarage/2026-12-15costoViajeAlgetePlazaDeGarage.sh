listarcadaviaje () {
cat *costoViajeAlgetePlazaDeGarage.txt | csvsql --no-header-row --tables t --query "SELECT *,ROUND ( b / 10.0, 2 ) as cadaviaje FROM t" | csvlook
}

listarcostoida () {
cat *costoViajeAlgetePlazaDeGarage.txt | csvsql --no-header-row --tables t --query "SELECT SUM( ROUND ( b / 10.0, 2 ) ) as costoida FROM t" | tail -n 1;
}

listarcostoidayvuelta () {
echo "scale=2;(( $(listarcostoida) *2))" | bc;
}
