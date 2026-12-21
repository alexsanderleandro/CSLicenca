-- Banco CSAgente — v5: perguntas prontas do mcp-sql
-- Rodar conectado ao banco CSAgente ANTES de publicar perguntas pelo CSLicenca. Idempotente: pode ser
-- executado mais de uma vez sem erro. Não mexe nas licenças.
--
-- A CEOSoftware publica pelo CSLicenca (aba "Perguntas prontas") a lista de perguntas que o mcp-sql
-- mostra no aplicativo de IA. Cada publicação grava uma versão nova; a vigente é a de maior versão. As
-- anteriores ficam como histórico: para voltar atrás, publique de novo o arquivo antigo (vira uma versão
-- nova). Na verificação diária da licença, o mcp-sql manda a versão que tem e a CSAPI devolve a mais nova
-- (campo perguntas_atualizadas), só para licenças válidas.

BEGIN;

CREATE TABLE IF NOT EXISTS csagente_perguntas (
  versao        integer PRIMARY KEY CHECK (versao > 0),
  conteudo      jsonb NOT NULL,
  publicado_em  timestamptz NOT NULL DEFAULT now(),
  publicado_por text
);

COMMENT ON TABLE csagente_perguntas IS 'Perguntas prontas do mcp-sql publicadas pelo CSLicenca; a vigente é a de maior versão';
COMMENT ON COLUMN csagente_perguntas.conteudo IS 'Arquivo perguntas.json (versao, atualizado_em, perguntas), com versao igual à da linha';

COMMIT;
