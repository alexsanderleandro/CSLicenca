-- Banco CSAgente — v7: perfis do mcp-sql (servidor SQL e banco em uso por licença)
-- Rodar conectado ao banco CSAgente. Idempotente: pode ser executado mais de uma vez sem erro. Não mexe nas
-- licenças. Antes dela, a CSAPI só deixa de registrar os perfis: a validação da licença funciona igual.
--
-- Na verificação diária da licença, cada perfil do mcp-sql manda o nome, o servidor SQL e o banco. Com a licença
-- validada, a CSAPI grava aqui uma linha por servidor e banco de cada licença, com o último usuário, a versão e a
-- data do último uso. O CSLicenca mostra esses dados no painel do CSAgente (coluna "Perfis em uso" da lista de
-- licenças e aba "Perfis do mcp-sql").

BEGIN;

CREATE TABLE IF NOT EXISTS csagente_perfis (
  tipo_licenca     text NOT NULL,
  chave            text NOT NULL,
  servidor         text NOT NULL,
  banco            text NOT NULL,
  perfil           text NOT NULL,
  cnpj             text NOT NULL DEFAULT '',
  usuario          text NOT NULL DEFAULT '',
  programa_versao  text NOT NULL DEFAULT '',
  primeiro_acesso  timestamptz NOT NULL DEFAULT now(),
  ultimo_acesso    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tipo_licenca, chave, servidor, banco)
);

COMMENT ON TABLE csagente_perfis IS 'Perfis do mcp-sql em uso (servidor SQL e banco) por licença, gravados pela CSAPI na validação';
COMMENT ON COLUMN csagente_perfis.chave IS 'Chave do registro da licença: coluna cnpj de clientes (lista de CNPJs)';
COMMENT ON COLUMN csagente_perfis.servidor IS 'Servidor SQL do perfil, em maiúsculas (ex.: CEOSOFT-008\SQL2025DEV)';
COMMENT ON COLUMN csagente_perfis.banco IS 'Banco de dados do perfil, em maiúsculas';
COMMENT ON COLUMN csagente_perfis.perfil IS 'Nome do perfil no mcp-sql (padrao = perfil padrão)';
COMMENT ON COLUMN csagente_perfis.cnpj IS 'CNPJ da última verificação (só dígitos)';

COMMIT;
