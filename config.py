"""
Gerenciamento de configurações salvas em JSON local.
"""
import os
import json
import sys


def get_app_dir():
    """Retorna o diretório onde o executável está rodando (ou o script em desenvolvimento)."""
    if getattr(sys, 'frozen', False):
        # PyInstaller: usa o diretório do executável
        return os.path.dirname(sys.executable)
    else:
        # Desenvolvimento: usa o diretório do script
        return os.path.dirname(os.path.abspath(__file__))


# Pastas onde as licenças (.key) geradas são gravadas, uma por módulo
LICENCAS_DIR = r'C:\CEOSoftware\Python\CSLicenca\Licencas'
LICENCAS_DIR_CSCOLETOR = os.path.join(LICENCAS_DIR, 'CSColetor')
LICENCAS_DIR_CSAGENTE = os.path.join(LICENCAS_DIR, 'CSAgente')

CONFIG_FILENAME = 'cslicenca_config.json'
# Nome usado antes da renomeação do projeto para CSLicenca; lido apenas como fallback.
LEGACY_CONFIG_FILENAME = 'cscollect_config.json'


def get_config_path():
    """Retorna o caminho completo do arquivo de configuração JSON (nome atual)."""
    return os.path.join(get_app_dir(), CONFIG_FILENAME)


def get_legacy_config_path():
    """Retorna o caminho do arquivo de configuração com o nome antigo."""
    return os.path.join(get_app_dir(), LEGACY_CONFIG_FILENAME)


def _read_json(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f'Aviso: erro ao carregar config ({os.path.basename(path)}): {e}')
        return {}


def load_config():
    """Carrega configurações do arquivo JSON. Retorna dict vazio se não existir.

    Se só existir o arquivo com o nome antigo (cscollect_config.json), lê dele
    e grava uma cópia com o nome atual. O arquivo antigo não é apagado.
    """
    path = get_config_path()
    if os.path.isfile(path):
        return _read_json(path)

    legacy_path = get_legacy_config_path()
    if not os.path.isfile(legacy_path):
        return {}

    config = _read_json(legacy_path)
    if config and save_config(config):
        print(f'Configuração migrada de {LEGACY_CONFIG_FILENAME} para {CONFIG_FILENAME}')
    return config


def save_config(config_dict):
    """Salva configurações no arquivo JSON."""
    path = get_config_path()
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(config_dict, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f'Erro ao salvar config: {e}')
        return False


def get_database_config():
    """Retorna a configuração de banco a partir do JSON ou variáveis de ambiente.
    
    Prioridade:
    1. Variável de ambiente DATABASE_URL
    2. Arquivo JSON local (database_url)
    
    Retorna: dict com chaves 'type' ('sql'), 'url'
    """
    # Prioridade 1: DATABASE_URL de env
    db_url = os.environ.get('DATABASE_URL') or os.environ.get('NEON_DATABASE_URL')
    if db_url:
        return {'type': 'sql', 'url': db_url}
    
    # Prioridade 2: arquivo JSON
    config = load_config()
    if config.get('database_url'):
        return {'type': 'sql', 'url': config['database_url']}
    
    return None


def get_csagente_database_url():
    """Retorna a connection string do banco CSAgente (licenças do app CSAgente).

    Prioridade:
    1. Variável de ambiente CSAGENTE_DATABASE_URL
    2. Arquivo JSON local (csagente_database_url)

    Retorna string vazia se não estiver configurada.
    """
    url = os.environ.get('CSAGENTE_DATABASE_URL')
    if url:
        return url.strip()
    return (load_config().get('csagente_database_url') or '').strip()


def get_api_config():
    """Retorna a configuração da API do JSON local.

    Retorna: dict com chaves 'api_url', 'api_token', 'database_url' e
    'csagente_database_url' (podem ser strings vazias).
    """
    config = load_config()
    return {
        'api_url': config.get('api_url', ''),
        'api_token': config.get('api_token', ''),
        'database_url': config.get('database_url', ''),
        'csagente_database_url': config.get('csagente_database_url', ''),
    }


def save_api_config(api_url: str, api_token: str, database_url: str, csagente_database_url: str = None):
    """Salva as configurações de API no arquivo JSON local.

    Mantém outras chaves existentes e atualiza api_url, api_token, database_url
    e, quando informado (não None), csagente_database_url.
    """
    config = load_config()
    config['api_url'] = api_url.strip()
    config['api_token'] = api_token.strip()
    config['database_url'] = database_url.strip()
    if csagente_database_url is not None:
        config['csagente_database_url'] = csagente_database_url.strip()
    return save_config(config)


def configure_database_interactive():
    """Menu interativo para configurar a conexão com o banco."""
    print('\n=== Configuração de Banco de Dados ===')
    print('Digite a connection string (DATABASE_URL) do PostgreSQL.')
    print('Formato: postgresql://user:password@host:port/database')
    print('\nPressione Enter sem digitar nada para cancelar.\n')
    
    url = input('DATABASE_URL: ').strip()
    
    if not url:
        print('Cancelado.')
        return
    
    config = load_config()
    config['database_url'] = url
    
    if save_config(config):
        print(f'\n✓ Configuração salva em: {get_config_path()}')
    else:
        print('\n✗ Erro ao salvar configuração')


if __name__ == '__main__':
    # Teste/configuração interativa
    configure_database_interactive()
