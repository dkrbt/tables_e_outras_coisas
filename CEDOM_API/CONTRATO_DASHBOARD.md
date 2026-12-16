# Contrato da API do Dashboard de Resultados (v1)

Todas as rotas exigem sessão (cookie) e passam pelo Caddy (`/api/*`).
Escritas (POST/PUT/DELETE) exigem `Content-Type: application/json` e `Origin` do próprio site,
como o resto da API. Respostas de erro: `{"erro": "mensagem"}` com 400/401/403/404/409/413.

Papéis (decisão do usuário em 15/12/2026):
- `leitura`: só números agregados por turma. Nada nominal (sem `allStudents`, sem `topAbsences`, sem pauta, sem anotações, sem divergências).
- `secretaria` e `direcao`: tudo. Escritas exigem a permissão `editar` (as duas têm).

## GET /api/dashboard/dados

Devolve os dados no MESMO formato das variáveis que o `dashboard_V0_00_05.html` tinha embutidas:

```json
{
  "meta": { "ano": 2026, "importado_em": "2026-12-15T15:00:00-03:00", "nominal": true,
            "periodos": ["B1","B2","B3","B4","ANUAL"] },
  "bimestresData": { "B1": [ <turma> ], "B2": [...], "B3": [...], "B4": [...] },
  "anualData": [ <turma> ]
}
```

`<turma>` = `{name, totalStudents, averageYield, attendanceRate, freqAnual, studentsAbove6, studentsBelow6, niveis, totalFaltas, subjects, topAbsences, allStudents}`, idêntico ao original.
Cada item de `allStudents` ganha dois campos: `alunoId` (id do aluno no cadastro CEDOM ou `null`) e `vinculo` (`"exato"|"nome_original"|"remanejado"|"manual"|"sem_par"|"ambiguo"`).

Para `leitura`: `meta.nominal = false`, `allStudents = []` e `topAbsences = []` em todas as turmas.
Sem importação feita: `404 {"erro": "Nenhum resultado importado ainda"}`.

## Pauta do Conselho (secretaria/direção)

Mesmo formato que o dashboard guardava em `localStorage['dashDelfino:pauta']`:
`{ "<turma>": { "<nome do aluno>": [ {id, data, periodo, situacoes:[...], encaminhamento, responsavel, prazo, obs} ] } }`

- `GET /api/dashboard/pauta` → `{"pauta": {...}}` (só registros não excluídos; `id` numérico do servidor)
- `POST /api/dashboard/pauta` corpo `{"turma":"6A","nome":"...","registro":{data, periodo, situacoes, encaminhamento, responsavel, prazo, obs}}` → `201 {"registro": {...com id}}`
- `DELETE /api/dashboard/pauta/<id>` → `200 {"ok": true}` (exclusão lógica, auditada)
- `POST /api/dashboard/pauta/migrar` corpo `{"pauta": <formato acima>}` → `200 {"inseridos": n, "ignorados": m}`.
  Idempotente: registro igual (turma + nome + data + periodo + encaminhamento + obs) não entra duas vezes.

Limites: textos até 1000 caracteres; `<` e `>` recusados (400).

## Anotações / Plano de ação (secretaria/direção)

Chave = `"<periodo>:<turma>"`, igual ao `notesKey()` do dashboard (ex.: `"B3:6A"`, `"ALL_BIM:ALL"`).

- `GET /api/dashboard/anotacoes` → `{"anotacoes": {"B3:6A": {"texto", "responsavel", "data", "versao"}}}`
- `PUT /api/dashboard/anotacoes` corpo `{"chave":"B3:6A","texto":"...","responsavel":"...","data":"2026-12-15","versao":n|null}`
  → `200 {"versao": n+1}`; `409` se `versao` não for a atual (outra pessoa salvou antes). `versao: null` = criar.

## Divergências do cruzamento SIGE × CEDOM (secretaria/direção)

- `GET /api/dashboard/divergencias` → `{"divergencias": [{id, tipo, severidade, turma_sige, turma_cedom, nome_sige, aluno_id, detalhes, resolvida}], "resumo": {...contadores}}`
  Tipos: `SEM_PAR`, `AMBIGUO`, `TURMA_DIVERGENTE`, `SITUACAO_DIVERGENTE`, `NOME_VIA_ORIGINAL`, `SO_NO_CEDOM`.
- `PUT /api/dashboard/vinculos/<aluno_sige_id>` corpo `{"aluno_id": "123"|null}` → vincula à mão (preservado em reimportações) e marca as divergências do aluno como resolvidas.
