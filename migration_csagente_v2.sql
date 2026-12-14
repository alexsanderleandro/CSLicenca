-- Banco CSAgente — v2: tipo de licença, usuários e chave (cnpj, tipo_licenca)
-- Rodar conectado ao banco CSAgente, DEPOIS da migration_csagente_v1.sql.
-- Idempotente: pode ser executado mais de uma vez sem erro.

BEGIN;

ALTER TABLE clientes
  ADD COLUMN IF NOT EXISTS tipo_licenca  varchar(30),
  ADD COLUMN IF NOT EXISTS usuarios      text,
  ADD COLUMN IF NOT EXISTS qtde_usuarios integer;

-- Registros gravados antes desta versão não têm tipo nem usuários. Em vez de
-- inventar valores, a migration para e lista o que precisa ser corrigido.
DO $$
DECLARE
  pendentes text;
BEGIN
  SELECT string_agg(cnpj, ' | ') INTO pendentes
    FROM clientes
   WHERE tipo_licenca IS NULL OR usuarios IS NULL OR qtde_usuarios IS NULL;
  IF pendentes IS NOT NULL THEN
    RAISE EXCEPTION 'Licenças sem tipo_licenca/usuarios/qtde_usuarios: %. Preencha (UPDATE) ou apague esses registros e rode de novo.', pendentes;
  END IF;
END$$;

ALTER TABLE clientes
  ALTER COLUMN tipo_licenca  SET NOT NULL,
  ALTER COLUMN usuarios      SET NOT NULL,
  ALTER COLUMN qtde_usuarios SET NOT NULL;

ALTER TABLE clientes DROP CONSTRAINT IF EXISTS chk_clientes_tipo_licenca;
ALTER TABLE clientes
  ADD CONSTRAINT chk_clientes_tipo_licenca
  CHECK (tipo_licenca IN ('Anthropic/OpenAI/Google', 'CEOsoftware'));

-- O mesmo cliente pode ter uma licença de cada tipo: chave passa a ser (cnpj, tipo_licenca)
ALTER TABLE clientes DROP CONSTRAINT IF EXISTS clientes_pkey;
ALTER TABLE clientes ADD CONSTRAINT clientes_pkey PRIMARY KEY (cnpj, tipo_licenca);

COMMENT ON COLUMN clientes.tipo_licenca  IS 'Tipo da licença do CSAgente: Anthropic/OpenAI/Google ou CEOsoftware. Faz parte do token assinado';
COMMENT ON COLUMN clientes.usuarios      IS 'Usuários autorizados, separados por vírgula. Fazem parte do token assinado';
COMMENT ON COLUMN clientes.qtde_usuarios IS 'Quantidade de usuários contratados (uso interno/visual, fora do token assinado)';
COMMENT ON COLUMN clientes.cnpj          IS 'Um ou mais CNPJs separados por vírgula. Chave do registro junto com tipo_licenca';

COMMIT;
