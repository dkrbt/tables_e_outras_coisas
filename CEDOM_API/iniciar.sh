#!/bin/sh
# Mantém a API CEDOM rodando dentro do Alpine do Homedroid (reinicia se cair).
# Chamado no boot pelo /usr/local/bin/homedroid-aria2; o flock impede duas cópias.
BASE=/mnt/homedroid
exec 9>"$BASE/cedom-dados/.api.lock"
flock -n 9 || exit 0
while true; do
	python3 "$BASE/cedom-api/servidor.py" --dados "$BASE/cedom-dados" --segredo "$BASE/cedom-dados/segredo" \
		>>"$BASE/cedom-dados/api.log" 2>&1
	sleep 5
done
