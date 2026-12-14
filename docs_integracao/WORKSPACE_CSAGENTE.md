# CSAgente — Integração com a Licença gerada pelo CSLicenca

## Resumo
O CSLicenca gera, na aba **Licença CSAgente**, uma licença por **CNPJ e usuário**, **sem ID de
aparelho** e sem campos de API. Há dois tipos de licença:

- `Anthropic/OpenAI/Google`
- `CEOsoftware`

O mesmo cliente pode ter uma licença de cada tipo. O token tem o mesmo formato e a mesma
`MASTER_KEY` das licenças do CSColetor. O payload assinado leva `aplicativo = "CSAgente"`,
o `tipo_licenca` e a lista de `usuarios`. Alterar qualquer um deles invalida a assinatura.

---

## Pré-requisitos
- Copiar a mesma `MASTER_KEY` do CSLicenca para o projeto CSAgente (variável de ambiente ou `.env`).
  Sem a chave igual, a assinatura não confere.
- Banco CSAgente com a tabela `clientes` criada por `migration_csagente_v1.sql` e
  `migration_csagente_v2.sql`, nessa ordem.

---

## Arquivo `.key` (JSON UTF-8)
Nome padrão: `Licenca_CSAgente_<primeira empresa>_<tipo>.key`. A `/` do tipo vira `-`.
Exemplo: `Licenca_CSAgente_EMPRESA_A_Anthropic-OpenAI-Google.key`.

```json
{
  "aplicativo": "CSAgente",
  "tipo_licenca": "Anthropic/OpenAI/Google",
  "cnpjs": ["12345678000199", "98765432000188"],
  "nomes": ["EMPRESA A", "EMPRESA B"],
  "usuarios": ["Ana Souza", "Bruno Lima"],
  "token": "<base64url(payload)>.<base64url(hmac)>",
  "validade": "2027-12-31",
  "nome_cliente": "EMPRESA A,EMPRESA B",
  "sql_servidor": "SERVIDOR",
  "sql_banco": "BANCO",
  "qtde_cnpjs": 2,
  "qtde_usuarios": 2
}
```

- `validade` vazia (`""`) = sem validade. Nesse caso o token assinado traz `"9999-12-31"`.
- `qtde_cnpjs` e `qtde_usuarios` são só informativos e ficam fora do token.
- **Confie apenas no payload do token**, não nos campos soltos do envelope.

---

## Payload assinado (dentro do token)

| Campo | Descrição |
| --- | --- |
| aplicativo | Sempre `"CSAgente"` |
| tipo_licenca | `"Anthropic/OpenAI/Google"` ou `"CEOsoftware"` |
| cnpjs | Lista de CNPJs liberados |
| nomes | Nome de cada empresa, na mesma ordem dos CNPJs |
| usuarios | Lista de usuários autorizados (máx 50 caracteres cada, sem vírgula) |
| nome_cliente | Nomes separados por vírgula |
| validade | `YYYY-MM-DD` (`9999-12-31` = sem validade) |
| sql_servidor / sql_banco | Servidor e banco SQL do cliente |
| gerado_em | Data/hora da geração (ISO 8601) |

Não existem `ids_celular` nem campos de API.

---

## Validação no CSAgente
1. Ler o `.key` e pegar o campo `token`.
2. Separar em `payload_b64.assinatura_b64` (base64url sem padding).
3. Calcular `HMAC-SHA256(MASTER_KEY, bytes(payload))` e comparar em tempo constante com a assinatura.
4. Decodificar o payload (JSON UTF-8) e **exigir `aplicativo == "CSAgente"`**. Isso recusa licenças do CSColetor.
5. Liberar os recursos conforme `tipo_licenca`.
6. Conferir `validade` (data >= hoje).
7. Conferir se o CNPJ da empresa em uso está em `cnpjs` e se o usuário está em `usuarios`.
8. Opcional, online: conferir no banco se existe o registro com `cnpj`, `tipo_licenca` e o mesmo
   `token`, com `ativo = true`. Assim uma licença desativada ou regerada deixa de valer.

```python
import base64, hashlib, hmac, json
from datetime import date

TIPOS = ('Anthropic/OpenAI/Google', 'CEOsoftware')

def _b64u_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))

def validar_licenca_csagente(token: str, master_key: str, cnpj: str, usuario: str) -> dict:
    payload_b64, sig_b64 = token.split('.')
    dados = _b64u_decode(payload_b64)
    esperada = hmac.new(master_key.encode('utf-8'), dados, hashlib.sha256).digest()
    if not hmac.compare_digest(_b64u_decode(sig_b64), esperada):
        raise ValueError('Assinatura inválida')
    payload = json.loads(dados.decode('utf-8'))
    if payload.get('aplicativo') != 'CSAgente':
        raise ValueError('Licença não é do CSAgente')
    if payload.get('tipo_licenca') not in TIPOS:
        raise ValueError('Tipo de licença desconhecido')
    if payload.get('validade') and date.fromisoformat(payload['validade'][:10]) < date.today():
        raise ValueError('Licença expirada')
    if cnpj not in payload.get('cnpjs', []):
        raise ValueError('CNPJ não licenciado')
    if usuario.casefold() not in {u.casefold() for u in payload.get('usuarios', [])}:
        raise ValueError('Usuário não licenciado')
    return payload
```

Checagem online (passo 8):

```sql
SELECT ativo, validade
  FROM clientes
 WHERE tipo_licenca = %(tipo)s
   AND token = %(token)s
   AND %(cnpj)s = ANY (string_to_array(cnpj, ','));
```

---

## Banco CSAgente — tabela `clientes`
Chave primária: `(cnpj, tipo_licenca)`.

| Coluna | Tipo | Observação |
| --- | --- | --- |
| cnpj | text | CNPJs separados por vírgula |
| tipo_licenca | varchar(30) | `Anthropic/OpenAI/Google` ou `CEOsoftware` |
| token | text | Mesmo token do `.key` |
| nome_cliente | varchar(255) | Nomes separados por vírgula |
| usuarios | text | Usuários separados por vírgula |
| qtde_usuarios | integer | Quantidade de usuários contratados |
| validade | date | NULL = sem validade |
| ativo | boolean | Licença ativa |
| sql_servidor | varchar(30) | |
| sql_banco | varchar(30) | |
| reginclusao | timestamptz | |
| dataalteracao | timestamptz | Atualizada por trigger |
