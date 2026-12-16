#!/bin/sh
# Mantém a API CEDOM rodando dentro do Alpine do Homedroid (reinicia se cair).
# Chamado no boot pelo /usr/local/bin/homedroid-aria2; o flock impede duas cópias.
BASE=/mnt/homedroid
exec 9>"$BASE/cedom-dados/.api.lock"
flock -n 9 || exit 0
# Implantação contínua: busca no GitHub cada commit da main aprovado no CI (ver implantar.py)
(while true; do
	python3 "$BASE/cedom-api/implantar.py" --base "$BASE" >>"$BASE/cedom-dados/implantar.log" 2>&1
	sleep 60
done) &
while true; do
	python3 "$BASE/cedom-api/servidor.py" --dados "$BASE/cedom-dados" --segredo "$BASE/cedom-dados/segredo" \
		>>"$BASE/cedom-dados/api.log" 2>&1
	sleep 5
done
