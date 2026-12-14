-- Banco CSAgente — v1: tabela de licenças do app CSAgente
-- Rodar conectado ao banco CSAgente (NÃO no banco do CSColetor).
-- Idempotente: pode ser executado mais de uma vez sem erro.

BEGIN;

CREATE TABLE IF NOT EXISTS clientes (
  cnpj          text         PRIMARY KEY,
  token         text         NOT NULL,
  nome_cliente  varchar(255) NOT NULL,
  validade      date,
  ativo         boolean      NOT NULL DEFAULT true,
  sql_servidor  varchar(30)  NOT NULL,
  sql_banco     varchar(30)  NOT NULL,
  reginclusao   timestamptz  NOT NULL DEFAULT now(),
  dataalteracao timestamptz  NOT NULL DEFAULT now()
);

COMMENT ON TABLE  clientes               IS 'Licenças do app CSAgente geradas pelo CSLicenca (sem ID de aparelho)';
COMMENT ON COLUMN clientes.cnpj          IS 'Um ou mais CNPJs separados por vírgula (chave do registro, como no CSColetor)';
COMMENT ON COLUMN clientes.token         IS 'Token assinado (HMAC-SHA256 com MASTER_KEY); payload traz aplicativo = CSAgente';
COMMENT ON COLUMN clientes.nome_cliente  IS 'Nomes das empresas separados por vírgula, pareados por posição com cnpj. Máx 30 caracteres cada';
COMMENT ON COLUMN clientes.validade      IS 'Validade da licença; NULL = sem validade';
COMMENT ON COLUMN clientes.ativo         IS 'Licença ativa';
COMMENT ON COLUMN clientes.sql_servidor  IS 'Nome do servidor SQL do cliente';
COMMENT ON COLUMN clientes.sql_banco     IS 'Nome do banco de dados do cliente';

-- Mantém dataalteracao atualizada em todo UPDATE (mesmo padrão do banco do CSColetor)
CREATE OR REPLACE FUNCTION trg_dataalteracao()
RETURNS trigger AS $$
BEGIN
  NEW.dataalteracao = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS set_dataalteracao ON clientes;
CREATE TRIGGER set_dataalteracao
  BEFORE UPDATE ON clientes
  FOR EACH ROW
  EXECUTE FUNCTION trg_dataalteracao();

COMMIT;
