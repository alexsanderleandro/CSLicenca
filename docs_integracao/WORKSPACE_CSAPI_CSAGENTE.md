# CSAPI — Validação online da licença do CSAgente

## Objetivo
Adicionar ao CSAPI (no Render) uma rota para o app **CSAgente** validar sua licença online.
As licenças do CSAgente são geradas pelo **CSLicenca** e gravadas no banco Neon **CSAgente**,
que é separado do banco do coletor. As rotas do coletor continuam como estão.

A rota confirma que a licença existe, está ativa, está dentro da validade, que o usuário está
autorizado e que o token apresentado é o mesmo gravado no banco. Um token gerado de novo ou
uma licença desativada deixa de valer na hora.

---

## Pré-requisitos
1. Banco CSAgente com a tabela `clientes` criada pelas migrations do CSLicenca
   (`migration_csagente_v1.sql` e `migration_csagente_v2.sql`). Elas já foram aplicadas.
   A `migration_csagente_v3.sql` (tokens anteriores, ver "Token anterior") é opcional para a rota.
2. No Render, adicionar a variável de ambiente `CSAGENTE_DATABASE_URL` com a connection string
   do banco CSAgente (a URL termina em `/CSAgente?sslmode=require`).
3. A connection string fica só no servidor. O CSAgente nunca acessa o Neon direto.

---

## Tabela `clientes` (banco CSAgente)
Chave primária: `(cnpj, tipo_licenca)`. O mesmo cliente pode ter uma licença de cada tipo.

| Coluna | Tipo | Conteúdo |
| --- | --- | --- |
| cnpj | text | Um ou mais CNPJs separados por vírgula (só dígitos) |
| tipo_licenca | varchar(30) | `Anthropic/OpenAI/Google` ou `CEOsoftware` |
| token | text | Token da licença, igual ao do arquivo `.key` |
| nome_cliente | varchar(255) | Nomes das empresas separados por vírgula, na ordem dos CNPJs |
| usuarios | text | Usuários autorizados separados por vírgula |
| qtde_usuarios | integer | Quantidade de usuários contratados |
| validade | date | NULL = sem validade |
| ativo | boolean | Licença ativa |
| sql_servidor | varchar(30) | Servidor SQL do cliente |
| sql_banco | varchar(30) | Banco SQL do cliente |
| reginclusao | timestamptz | Data de inclusão |
| dataalteracao | timestamptz | Data da última alteração |

---

## Rota `POST /csagente/validar-licenca`
Usa a mesma autenticação das rotas do coletor no CSAPI.

### Entrada (JSON)

```json
{
  "cnpj": "12345678000199",
  "tipo_licenca": "Anthropic/OpenAI/Google",
  "usuario": "Ana Souza",
  "token": "<campo token do arquivo .key>"
}
```

Os quatro campos são obrigatórios. Tratamento de cada um:

- `cnpj`: manter só os dígitos.
- `tipo_licenca`: aceitar só os dois valores da tabela.
- `usuario`: remover espaços nas pontas e comparar sem diferenciar maiúsculas de minúsculas.
- `token`: comparar exatamente, em tempo constante.

### Saída quando válida (200)

```json
{
  "ok": true,
  "mensagem": "Licença válida",
  "tipo_licenca": "Anthropic/OpenAI/Google",
  "cnpj": "12345678000199",
  "nome_cliente": "EMPRESA A",
  "usuario": "Ana Souza",
  "validade": "2027-12-31",
  "sql_servidor": "SERVIDOR",
  "sql_banco": "BANCO"
}
```

- `nome_cliente` é o nome da empresa do CNPJ informado (mesma posição na lista).
- `validade` é `null` quando a licença não tem validade.
- Não devolver a lista completa de usuários nem dados de outros CNPJs do registro. Única exceção:
  o campo `licenca_atualizada`, abaixo.

#### Token anterior: `licenca_atualizada`
Cada gravação no CSLicenca gera um token novo, e o `.key` que está no cliente deixa de conferir.
Para o cliente não ficar parado até alguém copiar o `.key` novo, a rota aceita um token **anterior**
da mesma licença:

1. Os tokens substituídos ficam na tabela `clientes_tokens_anteriores`, preenchida por um trigger
   da tabela `clientes` (`migration_csagente_v3.sql` do CSLicenca) a cada UPDATE que troca o token
   e a cada DELETE.
2. Quando nenhuma linha da consulta tem o token enviado, a rota procura o token nessa tabela,
   substituído há no máximo **180 dias** (`DIAS_TOKEN_ANTERIOR`). Se achar, vale a licença atual
   (das linhas da consulta) que tem ao menos um CNPJ em comum com a licença daquele token.
3. As verificações seguintes (ativo, validade, usuário) são feitas na licença **atual**. Desativar,
   vencer, tirar o usuário ou tirar o CNPJ continuam recusando na hora.
4. A resposta 200 ganha o token atual, para o cliente regravar o `.key`:

```json
{ "ok": true, "...": "...", "licenca_atualizada": { "token": "<token atual>" } }
```

- Só o token é devolvido: ele já traz, assinados, os dados da licença (CNPJs, nomes, usuários,
  validade). Quem recebe já tinha esses dados no `.key` anterior da mesma licença.
- Sem a tabela (migration v3 não aplicada), a rota funciona como antes, sem a troca.
- Gerar a licença de novo **não revoga mais** o `.key` antigo durante 180 dias. Para revogar na
  hora, desative a licença, mude a validade ou tire o usuário/CNPJ. Para invalidar só os tokens
  antigos: `DELETE FROM clientes_tokens_anteriores WHERE cnpj LIKE '%<cnpj>%';`.

### Saídas de erro
Todas no formato `{"ok": false, "motivo": "<código>", "mensagem": "<texto>"}`.

| HTTP | motivo | Quando |
| --- | --- | --- |
| 400 | parametro_invalido | Campo ausente, CNPJ sem dígitos ou tipo fora dos dois valores |
| 404 | licenca_nao_encontrada | Nenhum registro com esse CNPJ e esse tipo |
| 403 | token_invalido | Existe registro com esse CNPJ e tipo, mas o token é diferente e não é um token anterior da mesma licença (substituído há até 180 dias) |
| 403 | licenca_desativada | `ativo = false` |
| 403 | licenca_expirada | `validade` anterior à data de hoje |
| 403 | usuario_nao_autorizado | Usuário fora da lista `usuarios` |

As verificações seguem a ordem da tabela, de cima para baixo.

---

## Consulta no banco

```sql
SELECT cnpj, tipo_licenca, token, nome_cliente, usuarios, validade, ativo,
       sql_servidor, sql_banco
  FROM clientes
 WHERE tipo_licenca = %(tipo_licenca)s
   AND %(cnpj)s = ANY (string_to_array(replace(cnpj, ' ', ''), ','));
```

O mesmo CNPJ pode aparecer em mais de um registro do mesmo tipo, em grupos de CNPJs
diferentes. Por isso a consulta pode voltar mais de uma linha. O registro válido é o que tem o
mesmo token. Se houver linhas mas nenhuma com o token, a rota procura o token em
`clientes_tokens_anteriores` (ver "Token anterior"); sem ele, a resposta é `token_invalido`.

---

## Implementação de referência (Python + psycopg 3)
A lógica não depende de framework. Ligue `validar_licenca_csagente()` à rota usada no CSAPI.

```python
import hmac
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

TIPOS_LICENCA = ('Anthropic/OpenAI/Google', 'CEOsoftware')
FUSO = ZoneInfo('America/Sao_Paulo')

SQL = """
SELECT cnpj, tipo_licenca, token, nome_cliente, usuarios, validade, ativo,
       sql_servidor, sql_banco
  FROM clientes
 WHERE tipo_licenca = %(tipo_licenca)s
   AND %(cnpj)s = ANY (string_to_array(replace(cnpj, ' ', ''), ','))
"""


class ErroLicenca(Exception):
    def __init__(self, http_status: int, motivo: str, mensagem: str):
        super().__init__(mensagem)
        self.http_status, self.motivo, self.mensagem = http_status, motivo, mensagem


def _lista(valor) -> list:
    return [v.strip() for v in str(valor or '').split(',') if v.strip()]


def validar_licenca_csagente(dados: dict) -> dict:
    cnpj = ''.join(ch for ch in str(dados.get('cnpj') or '') if ch.isdigit())
    tipo = str(dados.get('tipo_licenca') or '').strip()
    usuario = str(dados.get('usuario') or '').strip()
    token = str(dados.get('token') or '').strip()
    if not (cnpj and usuario and token) or tipo not in TIPOS_LICENCA:
        raise ErroLicenca(400, 'parametro_invalido',
                          'Informe cnpj, tipo_licenca (Anthropic/OpenAI/Google ou CEOsoftware), usuario e token.')

    with psycopg.connect(os.environ['CSAGENTE_DATABASE_URL'], row_factory=dict_row) as conn:
        linhas = conn.execute(SQL, {'cnpj': cnpj, 'tipo_licenca': tipo}).fetchall()

    if not linhas:
        raise ErroLicenca(404, 'licenca_nao_encontrada', 'Licença não encontrada para este CNPJ e tipo.')

    registro = next(
        (r for r in linhas if hmac.compare_digest(str(r['token']).encode(), token.encode())),
        None,
    )
    if registro is None:
        raise ErroLicenca(403, 'token_invalido', 'Token da licença não confere. Solicite a licença atualizada.')
    if not registro['ativo']:
        raise ErroLicenca(403, 'licenca_desativada', 'Licença desativada.')

    validade = registro['validade']
    if isinstance(validade, datetime):
        validade = validade.date()
    if validade is not None and validade < datetime.now(FUSO).date():
        raise ErroLicenca(403, 'licenca_expirada', 'Licença expirada.')

    if usuario.casefold() not in {u.casefold() for u in _lista(registro['usuarios'])}:
        raise ErroLicenca(403, 'usuario_nao_autorizado', 'Usuário não autorizado nesta licença.')

    cnpjs = _lista(registro['cnpj'])
    nomes = _lista(registro['nome_cliente'])
    # Licenças com um único nome para vários CNPJs usam o mesmo nome em todos
    if len(nomes) == 1:
        nomes = nomes * len(cnpjs)
    idx = cnpjs.index(cnpj)
    return {
        'ok': True,
        'mensagem': 'Licença válida',
        'tipo_licenca': registro['tipo_licenca'],
        'cnpj': cnpj,
        'nome_cliente': nomes[idx] if idx < len(nomes) else cnpj,
        'usuario': usuario,
        'validade': validade.isoformat() if isinstance(validade, date) else None,
        'sql_servidor': registro['sql_servidor'],
        'sql_banco': registro['sql_banco'],
    }
```

Na rota: em caso de sucesso, devolver 200 com o dicionário retornado. Em `ErroLicenca`,
devolver `e.http_status` com `{"ok": false, "motivo": e.motivo, "mensagem": e.mensagem}`.

---

## Segurança
- Não gravar o `token` nem a connection string em logs. Para rastrear, registrar CNPJ, tipo,
  usuário e o `motivo` da resposta.
- Usar o pool de conexões que o CSAPI já tiver, em vez de abrir uma conexão por chamada, se
  houver um.
- O token prova que o `.key` é o atual. A assinatura HMAC do token é conferida pelo próprio
  CSAgente com a `MASTER_KEY`, então a API não precisa dessa chave.

---

## Checklist
- [ ] Variável `CSAGENTE_DATABASE_URL` configurada no Render
- [ ] Rota `POST /csagente/validar-licenca` com a mesma autenticação das rotas do coletor
- [ ] Validação dos quatro campos de entrada (400)
- [ ] Busca por CNPJ dentro da lista e por tipo
- [ ] Comparação do token em tempo constante
- [ ] Verificações de ativo, validade e usuário (403)
- [ ] Resposta sem a lista de usuários e sem dados de outros CNPJs
- [ ] Rotas do coletor inalteradas

---

## Testes
Preparar no banco CSAgente uma licença gerada pelo CSLicenca, por exemplo com CNPJs
`111,222`, tipo `Anthropic/OpenAI/Google` e usuários `Ana,Bruno`.

1. CNPJ `222`, tipo certo, usuário `ana`, token certo → 200, `nome_cliente` da segunda empresa.
2. Tipo `CEOsoftware` para o mesmo CNPJ (sem licença desse tipo) → 404 `licenca_nao_encontrada`.
3. Gerar a licença de novo no CSLicenca e testar com o token antigo → 200 com `licenca_atualizada`
   (com a migration v3); apagar o token em `clientes_tokens_anteriores` e repetir → 403 `token_invalido`.
4. Desmarcar "Ativa" e salvar no CSLicenca → 403 `licenca_desativada`.
5. Validade no passado → 403 `licenca_expirada`.
6. Usuário `Carla` → 403 `usuario_nao_autorizado`.
7. Sem o campo `token` ou com tipo `Lite` → 400 `parametro_invalido`.
8. Rotas do coletor continuam respondendo como antes.

---

## Uso no CSAgente
- O app lê o `.key`, confere a assinatura com a `MASTER_KEY` e chama esta rota enviando o
  `cnpj` da empresa em uso, o `tipo_licenca` e o `token` do `.key` e o `usuario` logado.
- Formato do `.key` e validação local: `WORKSPACE_CSAGENTE.md`, neste mesmo diretório.
