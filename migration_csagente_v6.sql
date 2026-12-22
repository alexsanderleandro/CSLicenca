-- Banco CSAgente — v6: acessos do mcp-sql (versão instalada e último uso)
-- Rodar conectado ao banco CSAgente. Idempotente: pode ser executado mais de uma vez sem erro. Não mexe nas
-- licenças. Antes dela, a CSAPI só deixa de registrar os acessos: a validação da licença funciona igual.
--
-- Na verificação diária da licença, o mcp-sql manda a versão do programa (programa_versao). Com a licença
-- validada, a CSAPI grava aqui uma linha por usuário e CNPJ, com a versão e a data do último uso. O CSLicenca
-- mostra esses dados no painel do CSAgente (aba "Acessos do mcp-sql"): quem está com versão antiga e quem
-- parou de usar.

BEGIN;

CREATE TABLE IF NOT EXISTS csagente_acessos (
  tipo_licenca     text NOT NULL,
  cnpj             text NOT NULL,
  usuario          text NOT NULL,
  chave            text NOT NULL DEFAULT '',
  programa_versao  text NOT NULL,
  primeiro_acesso  timestamptz NOT NULL DEFAULT now(),
  ultimo_acesso    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tipo_licenca, cnpj, usuario)
);

COMMENT ON TABLE csagente_acessos IS 'Último uso do mcp-sql por usuário e CNPJ, gravado pela CSAPI na validação da licença';
COMMENT ON COLUMN csagente_acessos.cnpj IS 'CNPJ da empresa validada (só dígitos)';
COMMENT ON COLUMN csagente_acessos.chave IS 'Chave do registro da licença: coluna cnpj de clientes (lista de CNPJs)';
COMMENT ON COLUMN csagente_acessos.programa_versao IS 'Versão do mcp-sql (version.py), ex.: 26.12.21 rev. 11';

COMMIT;
