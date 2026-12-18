-- Banco CSAgente — v3: tokens anteriores, para o mcp-sql atualizar o .key sozinho
-- Rodar conectado ao banco CSAgente, DEPOIS da migration_csagente_v2.sql.
-- Idempotente: pode ser executado mais de uma vez sem erro.
--
-- Cada gravação no CSLicenca gera um token novo, e o .key que está no cliente deixa de conferir.
-- O trigger abaixo guarda o token substituído (ou apagado) em clientes_tokens_anteriores. A CSAPI
-- aceita um token anterior de até 180 dias da mesma licença (um CNPJ em comum com a atual), valida
-- a licença atual e devolve o token novo, que o mcp-sql grava no .key.
--
-- Atenção: gerar um token novo deixa de servir para revogar um .key. Para cortar o acesso, desative a
-- licença, mude a validade ou tire o usuário/CNPJ. Para invalidar também os tokens antigos de um
-- cliente: DELETE FROM clientes_tokens_anteriores WHERE cnpj LIKE '%<cnpj>%';

BEGIN;

CREATE TABLE IF NOT EXISTS clientes_tokens_anteriores (
  token          text        PRIMARY KEY,
  cnpj           text        NOT NULL,
  tipo_licenca   varchar(30) NOT NULL,
  substituido_em timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE  clientes_tokens_anteriores                IS 'Tokens substituídos ou apagados em clientes (trigger trg_clientes_token_anterior). A CSAPI troca um token anterior pelo atual da mesma licença';
COMMENT ON COLUMN clientes_tokens_anteriores.cnpj           IS 'CNPJs da licença quando o token valia, separados por vírgula';
COMMENT ON COLUMN clientes_tokens_anteriores.substituido_em IS 'Quando o token deixou de valer. A CSAPI aceita até 180 dias depois';

CREATE INDEX IF NOT EXISTS idx_clientes_tokens_anteriores_data ON clientes_tokens_anteriores (substituido_em);

CREATE OR REPLACE FUNCTION clientes_guardar_token_anterior() RETURNS trigger AS $$
BEGIN
  IF OLD.token IS NOT NULL AND btrim(OLD.token) <> ''
     AND (TG_OP = 'DELETE' OR btrim(coalesce(NEW.token, '')) <> btrim(OLD.token)) THEN
    INSERT INTO clientes_tokens_anteriores (token, cnpj, tipo_licenca)
    VALUES (btrim(OLD.token), OLD.cnpj, OLD.tipo_licenca)
    ON CONFLICT (token) DO UPDATE
      SET cnpj = EXCLUDED.cnpj, tipo_licenca = EXCLUDED.tipo_licenca, substituido_em = now();
  END IF;
  RETURN NULL;
END
$$ LANGUAGE plpgsql;

-- UPDATE: o CSLicenca regrava a mesma licença (ON CONFLICT DO UPDATE).
-- DELETE: a lista de CNPJs mudou (a chave do registro muda: apaga o antigo e insere o novo).
DROP TRIGGER IF EXISTS trg_clientes_token_anterior ON clientes;
CREATE TRIGGER trg_clientes_token_anterior
  AFTER UPDATE OR DELETE ON clientes
  FOR EACH ROW EXECUTE FUNCTION clientes_guardar_token_anterior();

COMMIT;
