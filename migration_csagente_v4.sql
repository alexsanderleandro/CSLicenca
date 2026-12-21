-- Banco CSAgente — v4: token anterior ligado ao registro certo da licença
-- Rodar conectado ao banco CSAgente, DEPOIS da migration_csagente_v3.sql e ANTES de usar o CSLicenca
-- e a CSAPI novos. Idempotente: pode ser executado mais de uma vez sem erro.
--
-- Correção: a v3 guardava só os CNPJs da licença quando o token valia, e a CSAPI trocava o token
-- anterior pelo de "uma licença atual com um CNPJ em comum". Com o mesmo CNPJ em dois registros, a
-- CSAPI podia devolver o token do OUTRO registro, e o mcp-sql regravava o .key com a licença errada.
--
-- Agora cada token anterior guarda chave_atual: a chave (coluna cnpj) do registro de clientes que o
-- substituiu. O trigger grava a chave do registro alterado ou apagado; quando a lista de CNPJs muda, o
-- CSLicenca apaga o registro antigo, insere o novo e, na mesma transação, move chave_atual da chave
-- antiga para a nova. A CSAPI só troca o token pelo do registro com essa chave.
--
-- Tokens guardados antes desta migration recebem a chave de quando valiam. Se esse registro não existe
-- mais (a lista de CNPJs mudou depois), o token não é trocado: copie o .key novo no cliente.

BEGIN;

ALTER TABLE clientes_tokens_anteriores ADD COLUMN IF NOT EXISTS chave_atual text;
UPDATE clientes_tokens_anteriores SET chave_atual = cnpj WHERE chave_atual IS NULL;

COMMENT ON COLUMN clientes_tokens_anteriores.chave_atual IS 'Chave (coluna cnpj) do registro de clientes que substituiu este token. A CSAPI só troca pelo token desse registro';

CREATE INDEX IF NOT EXISTS idx_clientes_tokens_anteriores_chave ON clientes_tokens_anteriores (chave_atual, tipo_licenca);

CREATE OR REPLACE FUNCTION clientes_guardar_token_anterior() RETURNS trigger AS $$
BEGIN
  IF OLD.token IS NOT NULL AND btrim(OLD.token) <> ''
     AND (TG_OP = 'DELETE' OR btrim(coalesce(NEW.token, '')) <> btrim(OLD.token)) THEN
    INSERT INTO clientes_tokens_anteriores (token, cnpj, tipo_licenca, chave_atual)
    VALUES (btrim(OLD.token), OLD.cnpj, OLD.tipo_licenca, OLD.cnpj)
    ON CONFLICT (token) DO UPDATE
      SET cnpj = EXCLUDED.cnpj, tipo_licenca = EXCLUDED.tipo_licenca,
          chave_atual = EXCLUDED.chave_atual, substituido_em = now();
  END IF;
  RETURN NULL;
END
$$ LANGUAGE plpgsql;

COMMIT;
