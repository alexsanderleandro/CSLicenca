import sys
import os
import json
from typing import Optional, List, Dict, Any, Callable, Tuple
# pyrefly: ignore [missing-import]
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QLineEdit,
    QDateEdit,
    QSpinBox,
    QCheckBox,
    QRadioButton,
    QButtonGroup,
    QLabel,
    QFileDialog,
    QMessageBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QAbstractItemView,
    QMenu,
    QGridLayout,
)
# pyrefly: ignore [missing-import]
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor
# pyrefly: ignore [missing-import]
from PySide6.QtCore import QDate, Qt, QPointF

from licenca import (
    gerar_licenca,
    salvar_licenca,
    carregar_licenca_de_arquivo,
    carregar_licenca_de_conteudo,
    registrar_tokens_por_cnpjs_single,
    gerar_activation_token,
    listar_clientes,
    listar_activation_tokens,
    resolver_nomes,
    APLICATIVO_CSAGENTE,
    TIPOS_LICENCA_CSAGENTE,
    SEGMENTOS_CSAGENTE,
    MAX_SEGMENTOS_CSAGENTE,
    MAX_USUARIO_CSAGENTE,
    verificar_licenca,
    nome_arquivo_licenca_csagente,
    gerar_licenca_csagente,
    salvar_licenca_csagente,
    registrar_licenca_csagente,
    listar_acessos_csagente,
    listar_clientes_csagente,
    listar_perfis_csagente,
)
import perguntas_prontas
try:
    from config import configure_database_interactive, get_database_config, get_config_path, load_config, get_api_config, save_api_config
except ImportError:
    configure_database_interactive = None
    get_database_config = None
    get_config_path = None
    load_config = None
    get_api_config = None
    save_api_config = None
from config import LICENCAS_DIR_CSCOLETOR, LICENCAS_DIR_CSAGENTE
from version import VERSION
from styles import LightTheme, apply_theme


def _make_icon(kind: str, color: str, size: int = 16) -> QIcon:
    """Desenha um ícone vetorial simples (evita depender de arquivos de asset)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.6)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == 'gear':
        cx, cy, r = size / 2, size / 2, size * 0.22
        painter.drawEllipse(QPointF(cx, cy), r, r)
        for i in range(8):
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(i * 45)
            painter.drawLine(QPointF(0, -size * 0.32), QPointF(0, -size * 0.44))
            painter.restore()
    elif kind == 'key':
        r = size * 0.2
        painter.drawEllipse(QPointF(size * 0.32, size * 0.32), r, r)
        painter.drawLine(QPointF(size * 0.46, size * 0.46), QPointF(size * 0.84, size * 0.84))
        painter.drawLine(QPointF(size * 0.68, size * 0.68), QPointF(size * 0.8, size * 0.56))

    painter.end()
    return QIcon(pixmap)


class LicencaWindow(QMainWindow):
    """Janela principal da aplicação de gerenciamento de licenças.

    Fornece UI para adicionar múltiplos CNPJs e IDs de celular, definir validade,
    gerar tokens assinados e salvar/carregar o arquivo `licenca.key`.
    """
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle('Gerenciador de Licença')
        self._setup_layout()
        self.current_path = None
        self.original_cnpjs_str = None  # Armazena a string original de CNPJs para detectar mudanças
        # Mesmo controle, para a aba "Licença CSAgente": chave (cnpj, tipo) do registro carregado
        self.ag_current_path = None
        self.ag_chave_original: Optional[Tuple[str, str]] = None

    def _find_asset(self, *names: str) -> Optional[str]:
        """Busca por um asset entre os nomes fornecidos na pasta assets."""
        base = os.path.dirname(__file__)
        for name in names:
            path = os.path.join(base, 'assets', name)
            if os.path.exists(path):
                return path
        return None

    def _setup_layout(self) -> None:
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        # Cada módulo tem sua aba de licença seguida do seu painel
        self.coletor_tab = self._setup_licenca_tab()
        self.tabs.addTab(self.coletor_tab, 'Licença CSColetor')
        self.painel_coletor_tab = self._setup_painel_coletor_tab()
        self.tabs.addTab(self.painel_coletor_tab, 'Painel CSColetor')
        self.csagente_tab = self._setup_csagente_tab()
        self.tabs.addTab(self.csagente_tab, 'Licença CSAgente')
        self.painel_csagente_tab = self._build_clientes_csagente_subtab()
        self.tabs.addTab(self.painel_csagente_tab, 'Painel CSAgente')
        self.tabs.addTab(self._setup_perguntas_tab(), 'Perguntas prontas')
        self.tabs.addTab(self._setup_admin_tab(), 'Administrativo')

    def _setup_admin_tab(self) -> QWidget:
        """Aba com os itens administrativos (configuração da API e dos bancos)."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        layout.addWidget(self._section_caption('Configuração'))
        row = QHBoxLayout()
        btn_config_db = QPushButton(' Config API')
        btn_config_db.setObjectName('admin')
        btn_config_db.setIcon(_make_icon('gear', LightTheme.ADMIN))
        btn_config_db.setToolTip('URL e token da API, URL do banco do coletor e do banco CSAgente')
        btn_config_db.clicked.connect(self.configure_api)
        row.addWidget(btn_config_db)
        row.addStretch(1)
        layout.addLayout(row)

        # Situação atual (sem exibir valores: só se cada item está preenchido)
        self.admin_status_form = QFormLayout()
        self.admin_status_labels = {}
        for chave, titulo in (
            ('api_url', 'URL da API:'),
            ('api_token', 'Token de autorização:'),
            ('database_url', 'URL do banco (CSColetor):'),
            ('csagente_database_url', 'URL do banco CSAgente:'),
        ):
            lbl = QLabel()
            self.admin_status_labels[chave] = lbl
            self.admin_status_form.addRow(titulo, lbl)
        self.admin_config_path_label = QLabel()
        self.admin_config_path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.admin_status_form.addRow('Arquivo de configuração:', self.admin_config_path_label)
        layout.addLayout(self.admin_status_form)
        layout.addStretch(1)

        self._atualizar_status_admin()
        return tab

    def _atualizar_status_admin(self) -> None:
        """Mostra se cada item da configuração está preenchido (nunca o valor)."""
        if not hasattr(self, 'admin_status_labels'):
            return
        atual = get_api_config() if get_api_config else {}
        for chave, lbl in self.admin_status_labels.items():
            lbl.setText('Configurado' if (atual.get(chave) or '').strip() else 'Não configurado')
        self.admin_config_path_label.setText(get_config_path() if get_api_config else '-')

    def _setup_licenca_tab(self) -> QWidget:
        central = QWidget()

        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        # Configuração de Ícone e Cabeçalho
        self.header_label = QLabel()
        logo_path = self._find_asset('logo.ico', 'logo.png')
        icon_path = self._find_asset('logo.ico', 'logo.svg', 'logo.png')
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))
        if logo_path:
            self.header_label.setPixmap(QIcon(logo_path).pixmap(48, 48))
            self.header_label.setFixedHeight(56)
            layout.addWidget(self.header_label)

        # O nome do cliente é informado por CNPJ, na seção de CNPJs (lista pareada).

        # Linhas de entrada modularizadas
        self._setup_sql_section(layout)
        self._setup_api_section(layout)
        self._setup_cnpj_section(layout)
        self._setup_celular_section(layout)
        self._setup_tipo_licenca_section(layout)
        self._setup_validade_section(layout)
        self._setup_actions_section(layout)

        # Rodapé / Versão
        self.gerado_em_label = QLabel('')
        layout.addWidget(self.gerado_em_label)

        self.version_label = QLabel(f'Versão: {VERSION}')
        layout.addWidget(self.version_label)

        return central

    def _setup_sql_section(self, layout: QVBoxLayout) -> None:
        self.sql_servidor_edit, self.sql_banco_edit = self._build_sql_row(layout)

    # --- Componentes compartilhados pelas abas do CSColetor e do CSAgente ---

    def _build_sql_row(self, layout: QVBoxLayout) -> Tuple[QLineEdit, QLineEdit]:
        """Linha com 'Servidor SQL' e 'Banco de dados' (máx 30). Retorna (servidor, banco)."""
        row_sql = QHBoxLayout()
        edits = []
        for titulo, placeholder in (
            ('Servidor SQL:', 'Nome do servidor SQL'),
            ('Banco de dados:', 'Nome do banco de dados'),
        ):
            col = QVBoxLayout()
            col.addWidget(QLabel(titulo))
            edit = QLineEdit()
            edit.setMaxLength(30)
            edit.setPlaceholderText(placeholder)
            col.addWidget(edit)
            row_sql.addLayout(col)
            edits.append(edit)
        layout.addLayout(row_sql)
        return edits[0], edits[1]

    @staticmethod
    def _build_qtde_row(layout: QVBoxLayout, titulo: str) -> QSpinBox:
        """Linha 'Quantidade de ... contratados' com um spin de 1 a 999."""
        row_qtde = QHBoxLayout()
        row_qtde.addWidget(QLabel(titulo))
        spin = QSpinBox()
        spin.setMinimum(1)
        spin.setMaximum(999)
        spin.setValue(1)
        row_qtde.addWidget(spin)
        row_qtde.addStretch(1)
        layout.addLayout(row_qtde)
        return spin

    @staticmethod
    def _build_validade_row(layout: QVBoxLayout) -> Tuple[QDateEdit, QCheckBox]:
        """Linha 'Validade' + 'Sem validade'. Retorna (data, checkbox)."""
        row = QHBoxLayout()
        row.addWidget(QLabel('Validade:'))
        validade = QDateEdit()
        validade.setCalendarPopup(True)
        validade.setDisplayFormat('yyyy-MM-dd')
        validade.setDate(QDate.currentDate())
        row.addWidget(validade)
        sem_validade_cb = QCheckBox('Sem validade')
        sem_validade_cb.toggled.connect(lambda checked: validade.setEnabled(not checked))
        row.addWidget(sem_validade_cb)
        layout.addLayout(row)
        return validade, sem_validade_cb

    @staticmethod
    def _aplicar_validade(validade: QDateEdit, sem_validade_cb: QCheckBox, vt: Any) -> None:
        """Preenche data + 'Sem validade' a partir de um valor 'YYYY-MM-DD' (vazio = sem validade)."""
        if not vt:
            sem_validade_cb.setChecked(True)
            validade.setEnabled(False)
            return
        sem_validade_cb.setChecked(False)
        d = QDate.fromString(str(vt)[:10], 'yyyy-MM-dd')
        validade.setDate(d if d.isValid() else QDate.currentDate())

    @staticmethod
    def _ler_validade(validade: QDateEdit, sem_validade_cb: QCheckBox) -> str:
        """'' quando 'Sem validade' está marcado, senão a data em 'YYYY-MM-DD'."""
        return '' if sem_validade_cb.isChecked() else validade.date().toString('yyyy-MM-dd')

    @staticmethod
    def _nome_arquivo_padrao(prefixo: str, nomes: List[str]) -> str:
        """Nome padrão do .key: '<prefixo>_<primeira empresa>.key' só com caracteres seguros."""
        _nome_arq = nomes[0] if nomes else ''
        safe = ''.join(ch for ch in _nome_arq if (ch.isalnum() or ch in (' ', '_', '-'))).strip().replace(' ', '_')
        return f'{prefixo}_{safe or "cliente"}.key'

    def _caminho_na_pasta_licencas(self, pasta: str, nome_arquivo: str, caminho_atual: Optional[str]) -> Optional[str]:
        """Caminho do .key na pasta de licenças do módulo (criada se não existir).

        Pede confirmação para sobrescrever, exceto quando é o mesmo arquivo que
        está aberto (carregado ou já salvo nesta sessão). None = cancelado.
        """
        try:
            os.makedirs(pasta, exist_ok=True)
        except OSError as e:
            QMessageBox.critical(self, 'Erro', f'Não foi possível criar a pasta de licenças:\n{pasta}\n\n{e}')
            return None
        path = os.path.join(pasta, nome_arquivo)
        mesmo_arquivo = bool(caminho_atual) and os.path.normcase(os.path.abspath(caminho_atual)) == os.path.normcase(path)
        if os.path.exists(path) and not mesmo_arquivo:
            resp = QMessageBox.question(self, 'Confirmar', f'O arquivo {path} já existe. Sobrescrever?')
            if resp != QMessageBox.Yes:
                return None
        return path

    @staticmethod
    def _abrir_pasta_licencas(path: str) -> None:
        """Abre no Explorer a pasta do módulo onde o .key foi gravado, com o arquivo selecionado."""
        try:
            import subprocess
            subprocess.Popen(['explorer', '/select,', os.path.normpath(path)])
        except Exception:
            try:
                os.startfile(os.path.dirname(path))
            except Exception:
                pass

    def _build_file_buttons(self, on_new: Callable, on_load: Callable, on_save: Callable) -> QVBoxLayout:
        """Grupo 'Arquivo' com os botões Novo, Carregar e Salvar licença."""
        file_group = QVBoxLayout()
        file_group.addWidget(self._section_caption('Arquivo'))
        file_row = QHBoxLayout()
        btn_new = QPushButton('Novo')
        btn_new.clicked.connect(on_new)
        file_row.addWidget(btn_new)
        btn_load = QPushButton('Carregar')
        btn_load.clicked.connect(on_load)
        file_row.addWidget(btn_load)
        btn_save = QPushButton('Salvar licença')
        btn_save.setObjectName('primary')
        btn_save.clicked.connect(on_save)
        file_row.addWidget(btn_save)
        file_group.addLayout(file_row)
        return file_group

    def _setup_api_section(self, layout: QVBoxLayout) -> None:
        row_api = QHBoxLayout()

        col_api_auth = QVBoxLayout()
        col_api_auth.addWidget(QLabel('API Authorization Token (máx 1000 caracteres):'))
        self.api_authorization_edit = QLineEdit()
        self.api_authorization_edit.setMaxLength(1000)  # Aumentado de 100 para suportar tokens JWT longos
        self.api_authorization_edit.setPlaceholderText('Token de autenticação da API')
        col_api_auth.addWidget(self.api_authorization_edit)
        row_api.addLayout(col_api_auth)

        col_api_db = QVBoxLayout()
        col_api_db.addWidget(QLabel('API Database URL (máx 100 caracteres):'))
        self.api_database_url_edit = QLineEdit()
        self.api_database_url_edit.setMaxLength(100)
        self.api_database_url_edit.setPlaceholderText('URL da base de dados da API')
        col_api_db.addWidget(self.api_database_url_edit)
        row_api.addLayout(col_api_db)

        layout.addLayout(row_api)

    def _build_list_editor(
        self,
        layout: QVBoxLayout,
        titulo: str,
        placeholder: str,
        on_validate: Optional[Callable[[str], str]] = None,
        placeholder_nome: Optional[str] = None,
        max_nome: int = 30,
    ) -> QListWidget:
        """Cria uma seção de lista com adição inline (sem popup) e remoção por seleção.

        Usado tanto para CNPJs quanto para IDs de celular — antes eram dois
        métodos quase-duplicados, um por seção.

        Com `placeholder_nome`, a lista vira **pareada**: cada item guarda um
        valor e um nome associado (usado pelos CNPJs, um nome de empresa por
        CNPJ). O texto do item é só exibição — os valores reais ficam em
        `Qt.UserRole` como `{'valor': ..., 'nome': ...}`, evitando parsing do
        rótulo. Use `_itens_pareados()` para ler de volta.
        """
        pareado = placeholder_nome is not None

        layout.addWidget(QLabel(titulo))
        list_widget = QListWidget()
        layout.addWidget(list_widget)

        row = QHBoxLayout()
        add_edit = QLineEdit()
        add_edit.setPlaceholderText(placeholder)
        row.addWidget(add_edit)
        nome_edit = None
        if pareado:
            nome_edit = QLineEdit()
            nome_edit.setMaxLength(max_nome)
            nome_edit.setPlaceholderText(placeholder_nome)
            row.addWidget(nome_edit)
        btn_add = QPushButton('+ Adicionar')
        row.addWidget(btn_add)
        btn_remove = QPushButton('Remover selecionado')
        row.addWidget(btn_remove)
        layout.addLayout(row)

        # Índice do item em edição (duplo clique), ou None se for uma adição nova.
        # Usa dict como "célula mutável" para poder ser lido/alterado pelas
        # closures abaixo sem precisar de `nonlocal` espalhado.
        editing_index = {'value': None}

        def _add():
            raw = add_edit.text().strip()
            if not raw:
                return
            clean = on_validate(raw) if on_validate else raw
            if not clean:
                return
            nome = nome_edit.text().strip() if nome_edit is not None else ''
            if pareado and not nome:
                QMessageBox.information(self, 'Info', 'Informe o nome da empresa deste CNPJ.')
                return
            idx_editando = editing_index['value']
            valores = [
                (list_widget.item(i).data(Qt.UserRole) or {}).get('valor')
                for i in range(list_widget.count())
                if i != idx_editando
            ]
            if clean in valores:
                QMessageBox.information(self, 'Info', 'Item já presente na lista.')
                add_edit.clear()
                return
            label = f'{clean} — {nome}' if pareado else clean
            if idx_editando is not None and 0 <= idx_editando < list_widget.count():
                item = list_widget.item(idx_editando)
                item.setText(label)
                item.setData(Qt.UserRole, {'valor': clean, 'nome': nome})
            else:
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, {'valor': clean, 'nome': nome})
                list_widget.addItem(item)
            editing_index['value'] = None
            add_edit.clear()
            if nome_edit is not None:
                nome_edit.clear()

        def _remove():
            row_idx = list_widget.currentRow()
            if row_idx >= 0:
                list_widget.takeItem(row_idx)
                # Qualquer remoção cancela uma edição em andamento, evitando
                # que `editing_index` fique apontando para a linha errada
                # depois que os índices da lista mudam de tamanho.
                editing_index['value'] = None

        def _start_edit(item: QListWidgetItem):
            dados = item.data(Qt.UserRole) or {}
            add_edit.setText(dados.get('valor') or item.text())
            if nome_edit is not None:
                nome_edit.setText(dados.get('nome') or '')
            editing_index['value'] = list_widget.row(item)
            add_edit.setFocus()
            add_edit.selectAll()

        btn_add.clicked.connect(_add)
        add_edit.returnPressed.connect(_add)
        if nome_edit is not None:
            nome_edit.returnPressed.connect(_add)
        btn_remove.clicked.connect(_remove)
        list_widget.itemDoubleClicked.connect(_start_edit)

        return list_widget

    @staticmethod
    def _itens_pareados(list_widget: QListWidget) -> Tuple[List[str], List[str]]:
        """Lê uma lista construída por `_build_list_editor`, devolvendo (valores, nomes).

        Aceita itens antigos sem `UserRole` (fallback para o texto do item).
        """
        valores: List[str] = []
        nomes: List[str] = []
        for i in range(list_widget.count()):
            item = list_widget.item(i)
            dados = item.data(Qt.UserRole) or {}
            valores.append(dados.get('valor') or item.text())
            nomes.append(dados.get('nome') or '')
        return valores, nomes

    @staticmethod
    def _preencher_lista_pareada(list_widget: QListWidget, valores: List[str], nomes: List[str]) -> None:
        """Repovoa uma lista pareada a partir de duas listas alinhadas por posição."""
        list_widget.clear()
        for i, valor in enumerate(valores):
            nome = nomes[i] if i < len(nomes) else ''
            item = QListWidgetItem(f'{valor} — {nome}')
            item.setData(Qt.UserRole, {'valor': valor, 'nome': nome})
            list_widget.addItem(item)

    def _setup_cnpj_section(self, layout: QVBoxLayout) -> None:
        self.qtde_cnpj_spin, self.cnpj_list = self._build_cnpj_editor(layout)

    def _build_cnpj_editor(self, layout: QVBoxLayout) -> Tuple[QSpinBox, QListWidget]:
        """Quantidade de CNPJs + lista pareada CNPJ/nome. Retorna (spin, lista)."""
        spin = self._build_qtde_row(layout, 'Quantidade de CNPJs contratados:')
        lista = self._build_list_editor(
            layout,
            'CNPJs e nomes das empresas liberadas (deve bater com a quantidade acima):',
            'CNPJ (apenas dígitos)',
            on_validate=lambda raw: ''.join(ch for ch in raw if ch.isdigit()),
            placeholder_nome='Nome da empresa (máx 30)',
        )
        return spin, lista

    def _setup_celular_section(self, layout: QVBoxLayout) -> None:
        self.qtde_device_spin = self._build_qtde_row(layout, 'Quantidade de devices contratados:')

        self.id_celular_list = self._build_list_editor(
            layout,
            'IDs de celular liberados (deve bater com a quantidade acima):',
            'ID do celular',
        )

    def _setup_tipo_licenca_section(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.addWidget(QLabel('Tipo de licença:'))
        self.tipo_licenca_group = QButtonGroup(self)
        self.tipo_licenca_lite_rb = QRadioButton('Lite')
        self.tipo_licenca_lite_rb.setChecked(True)
        self.tipo_licenca_pro_rb = QRadioButton('Pro')
        self.tipo_licenca_group.addButton(self.tipo_licenca_lite_rb)
        self.tipo_licenca_group.addButton(self.tipo_licenca_pro_rb)
        row.addWidget(self.tipo_licenca_lite_rb)
        row.addWidget(self.tipo_licenca_pro_rb)
        row.addStretch(1)
        layout.addLayout(row)

    def _get_tipo_licenca(self) -> str:
        return 'Pro' if self.tipo_licenca_pro_rb.isChecked() else 'Lite'

    def _setup_validade_section(self, layout: QVBoxLayout) -> None:
        self.validade, self.sem_validade_cb = self._build_validade_row(layout)

        self.ativa_cb = QCheckBox('Ativa (salvar como ativa no banco de dados)')
        self.ativa_cb.setChecked(True)
        layout.addWidget(self.ativa_cb)

    def _section_caption(self, text: str) -> QLabel:
        label = QLabel(text.upper())
        label.setProperty('role', 'caption')
        return label

    def _setup_actions_section(self, layout: QVBoxLayout) -> None:
        actions = QHBoxLayout()
        actions.setSpacing(20)

        actions.addLayout(self._build_file_buttons(self.new_license, self.load_license, self.save_license))

        admin_group = QVBoxLayout()
        admin_group.addWidget(self._section_caption('Administrativo'))
        admin_row = QHBoxLayout()
        btn_gen_token = QPushButton(' Gerar token')
        btn_gen_token.setObjectName('admin')
        btn_gen_token.setIcon(_make_icon('key', LightTheme.ADMIN))
        btn_gen_token.setToolTip('Gera token de ativação de uso único para o cliente ativar sem arquivo .key')
        btn_gen_token.clicked.connect(self.gerar_token_ativacao)
        admin_row.addWidget(btn_gen_token)
        admin_group.addLayout(admin_row)
        actions.addLayout(admin_group)

        actions.addStretch(1)
        layout.addLayout(actions)

    def configure_api(self) -> None:
        """Abre diálogo para configurar a URL da API, token de autorização e URL do banco."""
        if not get_api_config:
            QMessageBox.warning(self, 'Erro', 'Módulo config.py não disponível.')
            return

        current = get_api_config()

        dlg = QDialog(self)
        dlg.setWindowTitle('Configuração da API')
        dlg.setMinimumWidth(500)

        form = QFormLayout()

        api_url_edit = QLineEdit()
        api_url_edit.setText(current.get('api_url', ''))
        api_url_edit.setPlaceholderText('https://api.exemplo.com')
        form.addRow('URL da API:', api_url_edit)

        api_token_edit = QLineEdit()
        api_token_edit.setText(current.get('api_token', ''))
        api_token_edit.setPlaceholderText('Token de autorização Bearer')
        api_token_edit.setEchoMode(QLineEdit.Password)
        form.addRow('Token de autorização:', api_token_edit)

        db_url_edit = QLineEdit()
        db_url_edit.setText(current.get('database_url', ''))
        db_url_edit.setPlaceholderText('postgresql://user:pass@host:5432/db')
        form.addRow('URL do banco:', db_url_edit)

        csagente_db_url_edit = QLineEdit()
        csagente_db_url_edit.setText(current.get('csagente_database_url', ''))
        csagente_db_url_edit.setPlaceholderText('postgresql://user:pass@host:5432/CSAgente')
        csagente_db_url_edit.setToolTip('Connection string do banco CSAgente (licenças do app CSAgente)')
        form.addRow('URL do banco CSAgente:', csagente_db_url_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)

        main_layout = QVBoxLayout(dlg)
        main_layout.addLayout(form)
        main_layout.addWidget(buttons)

        if dlg.exec() == QDialog.Accepted:
            api_url = api_url_edit.text().strip()
            api_token = api_token_edit.text().strip()
            db_url = db_url_edit.text().strip()

            if not api_url:
                QMessageBox.warning(self, 'Atenção', 'A URL da API não pode ser vazia.')
                return
            if not api_url.startswith(('http://', 'https://')):
                QMessageBox.warning(self, 'Atenção', 'A URL da API deve começar com http:// ou https://')
                return

            if not api_token:
                QMessageBox.warning(self, 'Atenção', 'O token de autorização não pode ser vazio.')
                return

            if save_api_config:
                save_api_config(api_url, api_token, db_url,
                                csagente_database_url=csagente_db_url_edit.text().strip())
                QMessageBox.information(self, 'Sucesso', f'Configurações salvas em:\n{get_config_path()}')
                self._atualizar_status_admin()
                self._reload_clientes_csagente_table(avisar=False)

    def load_license(self) -> None:
        """Carrega um arquivo de licença (`.key`), valida e popula os campos da GUI.

        Em caso de erro exibe uma mensagem para o usuário.
        """
        path, _ = QFileDialog.getOpenFileName(self, 'Abrir licença', '', 'License files (*.key);;All files (*)')
        if not path:
            return
        try:
            payload, token = carregar_licenca_de_arquivo(path)
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao carregar: {e}')
            return

        if payload.get('aplicativo') == APLICATIVO_CSAGENTE:
            QMessageBox.warning(
                self, 'Licença do CSAgente',
                'Este arquivo é uma licença do CSAgente.\nAbra-o na aba "Licença CSAgente".'
            )
            return

        self._popular_campos_de_payload(payload)
        self.current_path = path
        QMessageBox.information(self, 'OK', 'Licença carregada com sucesso.')

    def _popular_campos_de_payload(self, payload: dict) -> None:
        """Preenche os campos da aba 'Licença CSColetor' a partir de um payload já obtido.

        Compartilhado por `load_license` (arquivo `.key`) e por
        `_carregar_cliente_do_painel` (registro do banco, via `arq_licenca`).
        """
        # popular campos de forma direta, removendo getattr redundantes
        self.sql_servidor_edit.setText(payload.get('sql_servidor', ''))
        self.sql_banco_edit.setText(payload.get('sql_banco', ''))
        self.api_authorization_edit.setText(payload.get('api_authorization', ''))
        self.api_database_url_edit.setText(payload.get('api_database_url', ''))

        cnpjs_carregados = payload.get('cnpjs', [])
        # `carregar_licenca_de_arquivo` já devolve `nomes` pareado com `cnpjs`,
        # aplicando a retrocompatibilidade de licenças com um único nome.
        self._preencher_lista_pareada(
            self.cnpj_list,
            cnpjs_carregados,
            payload.get('nomes', []),
        )
        # Armazena a string original de CNPJs para deletar registro antigo se modificar
        self.original_cnpjs_str = ','.join(cnpjs_carregados) if cnpjs_carregados else None
        self.id_celular_list.clear()
        for ic in payload.get('ids_celular', []):
            self.id_celular_list.addItem(ic)

        qtde_cnpjs = payload.get('qtde_cnpjs')
        if qtde_cnpjs is None:
            qtde_cnpjs = self.cnpj_list.count()
        self.qtde_cnpj_spin.setValue(max(1, qtde_cnpjs))

        qtde_devices = payload.get('qtde_devices')
        if qtde_devices is None:
            qtde_devices = self.id_celular_list.count()
        self.qtde_device_spin.setValue(max(1, qtde_devices))

        tipo_licenca = payload.get('tipo_licenca') or 'Lite'
        if tipo_licenca == 'Pro':
            self.tipo_licenca_pro_rb.setChecked(True)
        else:
            self.tipo_licenca_lite_rb.setChecked(True)

        self._aplicar_validade(self.validade, self.sem_validade_cb, payload.get('validade', ''))
        # mostra gerado_em se presente
        ge = payload.get('gerado_em')
        if ge:
            self.gerado_em_label.setText(f'Gerado em: {ge}')
        else:
            self.gerado_em_label.setText('')

    def save_license(self) -> None:
        """Gera o token de licença a partir dos campos e salva em arquivo.

        Valida que exista pelo menos um CNPJ e um ID de celular antes de gerar.
        """
        # Valida quantidades informadas x quantidade real de itens nas listas
        qtde_cnpjs = self.qtde_cnpj_spin.value()
        qtde_devices = self.qtde_device_spin.value()

        if self.cnpj_list.count() != qtde_cnpjs:
            QMessageBox.warning(
                self, 'Quantidade de CNPJs inválida',
                f'A quantidade informada ({qtde_cnpjs}) não corresponde ao número de CNPJs '
                f'cadastrados na lista ({self.cnpj_list.count()}).'
            )
            return

        if self.id_celular_list.count() != qtde_devices:
            QMessageBox.warning(
                self, 'Quantidade de devices inválida',
                f'A quantidade informada ({qtde_devices}) não corresponde ao número de devices '
                f'cadastrados na lista ({self.id_celular_list.count()}).'
            )
            return

        # collect
        cnpjs, nomes = self._itens_pareados(self.cnpj_list)
        ids_celular = [self.id_celular_list.item(i).text() for i in range(self.id_celular_list.count())]
        validade = self._ler_validade(self.validade, self.sem_validade_cb)
        tipo_licenca = self._get_tipo_licenca()

        # O banco e o envelope do .key recebem a string completa, separada por vírgula
        nome_cliente = ','.join(nomes)
        sql_servidor = self.sql_servidor_edit.text().strip()
        sql_banco = self.sql_banco_edit.text().strip()
        api_authorization = self.api_authorization_edit.text().strip()
        api_database_url = self.api_database_url_edit.text().strip()

        # Valida os dados gerando a licença antes de solicitar o caminho do arquivo (Item 18)
        try:
            lic_token = gerar_licenca(
                cnpjs, ids_celular, validade or '9999-12-31',
                nomes, sql_servidor, sql_banco,
                api_authorization=api_authorization,
                api_database_url=api_database_url,
                tipo_licenca=tipo_licenca,
            )
        except ValueError as e:
            QMessageBox.warning(self, 'Dados inválidos', str(e))
            return

        # Grava sempre na pasta de licenças do CSColetor; nome do arquivo: primeira empresa da licença
        path = self._caminho_na_pasta_licencas(
            LICENCAS_DIR_CSCOLETOR, self._nome_arquivo_padrao('Licenca_CSCollectManager', nomes), self.current_path)
        if not path:
            return

        try:
            # Obtém token de autorização e database_url da configuração da API
            api_cfg = get_api_config() if get_api_config else {}
            api_token = api_cfg.get('api_token', '').strip()
            if not api_token:
                QMessageBox.warning(
                    self, 'Atenção',
                    'Token de autorização não configurado.\nConfigure na aba "Administrativo" > "Config API".'
                )
                return

            api_url = api_cfg.get('api_url', '').strip() or None
            api_database_url_cfg = api_cfg.get('database_url', '').strip() or None
            
            # Validação automática de DSN Neon (Item 18)
            if api_database_url_cfg and 'neon.tech' in api_database_url_cfg:
                from urllib.parse import urlparse, urlunparse
                try:
                    p = urlparse(api_database_url_cfg)
                    if not p.path or p.path == '/':
                        api_database_url_cfg = urlunparse(p._replace(path='/neondb'))
                except Exception:
                    pass

            # Fallback: variável de ambiente DATABASE_URL
            if not api_database_url_cfg and get_database_config:
                db_config = get_database_config()
                if db_config and db_config.get('type') == 'sql':
                    api_database_url_cfg = db_config.get('url')

            meta = {
                'cnpjs': cnpjs,
                'nomes': nomes,
                'ids_celular': ids_celular,
                'validade': validade,
                'api_url': api_url,
                'nome_cliente': nome_cliente,
                'sql_servidor': sql_servidor,
                'sql_banco': sql_banco,
                'api_authorization': api_authorization,
                'api_database_url': api_database_url,
                'tipo_licenca': tipo_licenca,
            }
            conteudo_licenca = salvar_licenca(
                lic_token, path, payload_meta=meta,
                qtde_cnpjs=qtde_cnpjs, qtde_devices=qtde_devices,
            )
            
            # Registra no banco de dados (se configurado)
            try:
                # Cria registro único com CNPJs e IDs separados por vírgula
                cnpjs_str = ','.join(cnpjs)
                ids_str = ','.join(ids_celular)
                ativa = self.ativa_cb.isChecked()
                
                # Se a string de CNPJs mudou, deleta o registro antigo primeiro (Item 17)
                if self.original_cnpjs_str and self.original_cnpjs_str != cnpjs_str:
                    from licenca import deletar_registro_por_cnpjs
                    try:
                        deletar_registro_por_cnpjs(self.original_cnpjs_str)
                    except Exception as e:
                        import logging
                        logging.warning(f"[GUI] Falha ao deletar registro antigo ({self.original_cnpjs_str}): {e}")
                
                registrar_tokens_por_cnpjs_single(
                    cnpjs_str, ids_str, lic_token, validade, ativa,
                    nome_cliente, sql_servidor, sql_banco,
                    api_authorization=api_token,
                    api_database_url=api_database_url or '',
                    arq_licenca=conteudo_licenca,
                    qtde_cnpjs=qtde_cnpjs, qtde_devices=qtde_devices,
                    tipo_licenca=tipo_licenca,
                )
                
                self.original_cnpjs_str = cnpjs_str
                msg = f'Licença salva em: {path}\n\n✓ CNPJs registrados no banco com sucesso.'
            except Exception as e:
                msg = f'Licença salva em: {path}\n\n⚠ Aviso: falha ao registrar no banco: {e}'
            
            self.current_path = path
            QMessageBox.information(self, 'OK', msg)
            self._abrir_pasta_licencas(path)
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao salvar: {e}')

    def gerar_token_ativacao(self) -> None:
        """Gera token avulso de ativação para o cliente usar o fluxo 'Ativar Online'.

        Coleta Device ID, validade (horas) e operador em um único diálogo
        (antes eram 3 popups nativos encadeados).
        """
        cnpjs, _ = self._itens_pareados(self.cnpj_list)
        if not cnpjs:
            QMessageBox.warning(self, 'CNPJs obrigatórios', 'Adicione pelo menos um CNPJ antes de gerar o token.')
            return

        dlg = QDialog(self)
        dlg.setWindowTitle('Gerar token de ativação')
        dlg.setMinimumWidth(420)

        form = QFormLayout()

        device_id_edit = QLineEdit()
        device_id_edit.setPlaceholderText('Device ID exibido na tela de ativação do cliente')
        form.addRow('Device ID do cliente:', device_id_edit)

        ttl_spin = QSpinBox()
        ttl_spin.setRange(1, 720)
        ttl_spin.setValue(24)
        ttl_spin.setSuffix(' horas')
        form.addRow('Validade do token:', ttl_spin)

        operador_edit = QLineEdit()
        operador_edit.setPlaceholderText('Seu nome (para auditoria)')
        form.addRow('Operador:', operador_edit)

        tipo_licenca_row = QHBoxLayout()
        tipo_licenca_group = QButtonGroup(dlg)
        tipo_licenca_lite_rb = QRadioButton('Lite')
        tipo_licenca_lite_rb.setChecked(True)
        tipo_licenca_pro_rb = QRadioButton('Pro')
        tipo_licenca_group.addButton(tipo_licenca_lite_rb)
        tipo_licenca_group.addButton(tipo_licenca_pro_rb)
        tipo_licenca_row.addWidget(tipo_licenca_lite_rb)
        tipo_licenca_row.addWidget(tipo_licenca_pro_rb)
        tipo_licenca_row.addStretch(1)
        form.addRow('Tipo de licença:', tipo_licenca_row)

        cnpjs_label = QLabel(', '.join(cnpjs))
        cnpjs_label.setWordWrap(True)
        form.addRow('CNPJs incluídos:', cnpjs_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('Gerar token')
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)

        main_layout = QVBoxLayout(dlg)
        main_layout.addLayout(form)
        main_layout.addWidget(buttons)

        if dlg.exec() != QDialog.Accepted:
            return

        device_id_str = device_id_edit.text().strip()
        if not device_id_str:
            QMessageBox.warning(self, 'Device ID obrigatório',
                                'O Device ID é necessário para vincular o token ao celular do cliente.')
            return

        ttl_horas = ttl_spin.value()
        gerado_por_str = operador_edit.text().strip()
        tipo_licenca_str = 'Pro' if tipo_licenca_pro_rb.isChecked() else 'Lite'

        try:
            raw_token, expira_em = gerar_activation_token(
                cnpjs, device_id=device_id_str,
                ttl_horas=ttl_horas, gerado_por=gerado_por_str,
                tipo_licenca=tipo_licenca_str,
            )
        except Exception as e:
            QMessageBox.critical(self, 'Erro ao gerar token', str(e))
            return

        expira_str = expira_em.strftime('%d/%m/%Y %H:%M UTC')
        msg = (
            f'Token gerado com sucesso!\n\n'
            f'Token (copie e envie ao cliente):\n\n'
            f'{raw_token}\n\n'
            f'CNPJs: {", ".join(cnpjs)}\n'
            f'Device ID: {device_id_str}\n'
            f'Tipo de licença: {tipo_licenca_str}\n'
            f'Expira em: {expira_str}\n\n'
            f'⚠ Este token é exibido apenas uma vez e não pode ser recuperado.'
        )
        
        # Copiar para clipboard automaticamente com aviso de falha (Item 24)
        try:
            # pyrefly: ignore [missing-import]
            from PySide6.QtGui import QClipboard
            # pyrefly: ignore [missing-import]
            from PySide6.QtWidgets import QApplication as _QApp
            _QApp.clipboard().setText(raw_token)
            msg += '\n\n✓ Copiado para a área de transferência'
        except Exception as e:
            import logging
            logging.warning(f"[GUI] Falha ao copiar para o clipboard: {e}")
            msg += '\n\n⚠ Não foi possível copiar automaticamente — copie manualmente.'
        QMessageBox.information(self, 'Token de Ativação', msg)

    def new_license(self) -> None:
        """Limpa os campos da GUI para criar uma nova licença do zero.

        API Authorization Token e API Database URL vêm pré-preenchidos com os
        valores já salvos em "Config API", para não precisar copiar manualmente.
        """
        self.cnpj_list.clear()
        self.id_celular_list.clear()
        self.qtde_cnpj_spin.setValue(1)
        self.qtde_device_spin.setValue(1)
        self.tipo_licenca_lite_rb.setChecked(True)
        self.sem_validade_cb.setChecked(False)
        self.validade.setEnabled(True)
        self.validade.setDate(QDate.currentDate())
        self.ativa_cb.setChecked(True)
        self.gerado_em_label.setText('')
        self.sql_servidor_edit.setText('')
        self.sql_banco_edit.setText('')

        api_cfg = get_api_config() if get_api_config else {}
        self.api_authorization_edit.setText(api_cfg.get('api_token', ''))
        self.api_database_url_edit.setText(api_cfg.get('database_url', ''))

        self.current_path = None
        self.original_cnpjs_str = None
        QMessageBox.information(self, 'Novo', 'Criando nova licença — preencha os campos e clique em Salvar.')

    # ------------------------------------------------------------------
    # Aba "Licença CSAgente": licença por CNPJ + usuários, sem ID de aparelho,
    # com tipo próprio, gravada na tabela `clientes` do banco CSAgente
    # (chave: cnpj + tipo_licenca).
    # ------------------------------------------------------------------

    def _setup_csagente_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        layout.addWidget(self._section_caption('Licença do app CSAgente — por CNPJ e usuário, sem ID de aparelho'))

        # Tipo de licença: sem padrão, para não gravar um tipo errado sem querer
        row_tipo = QHBoxLayout()
        row_tipo.addWidget(QLabel('Tipo de licença:'))
        self.ag_tipo_group = QButtonGroup(self)
        self.ag_tipo_rbs: Dict[str, QRadioButton] = {}
        for tipo in TIPOS_LICENCA_CSAGENTE:
            rb = QRadioButton(tipo)
            self.ag_tipo_group.addButton(rb)
            self.ag_tipo_rbs[tipo] = rb
            row_tipo.addWidget(rb)
        row_tipo.addStretch(1)
        layout.addLayout(row_tipo)

        self.ag_sql_servidor_edit, self.ag_sql_banco_edit = self._build_sql_row(layout)
        self.ag_qtde_cnpj_spin, self.ag_cnpj_list = self._build_cnpj_editor(layout)

        self.ag_qtde_usuario_spin = self._build_qtde_row(layout, 'Quantidade de usuários contratados:')
        self.ag_usuario_list = self._build_list_editor(
            layout,
            'Usuários que vão utilizar a licença (deve bater com a quantidade acima):',
            f'Nome do usuário (máx {MAX_USUARIO_CSAGENTE}, sem vírgula)',
            on_validate=self._validar_usuario_digitado,
        )

        self._build_segmentos_csagente(layout)

        self.ag_validade, self.ag_sem_validade_cb = self._build_validade_row(layout)

        self.ag_ativa_cb = QCheckBox('Ativa (salvar como ativa no banco CSAgente)')
        self.ag_ativa_cb.setChecked(True)
        layout.addWidget(self.ag_ativa_cb)

        actions = QHBoxLayout()
        actions.addLayout(self._build_file_buttons(
            self.new_license_csagente, self.load_license_csagente, self.save_license_csagente,
        ))
        actions.addStretch(1)
        layout.addLayout(actions)

        self.ag_gerado_em_label = QLabel('')
        layout.addWidget(self.ag_gerado_em_label)
        return page

    def _build_segmentos_csagente(self, layout: QVBoxLayout) -> None:
        """Grade de caixas de seleção com os segmentos de atividade do cliente.

        Os segmentos vão no token da licença e definem quais perguntas prontas
        e orientações do ramo o mcp-sql mostra. Nenhum marcado = só as
        perguntas gerais. Passando de MAX_SEGMENTOS_CSAGENTE, a última marcada
        é desmarcada com um aviso.
        """
        layout.addWidget(QLabel(
            f'Segmento do cliente (até {MAX_SEGMENTOS_CSAGENTE}; define as perguntas prontas do ramo):'
        ))
        grade = QGridLayout()
        self.ag_segmento_cbs: Dict[str, QCheckBox] = {}
        for i, (chave, nome) in enumerate(SEGMENTOS_CSAGENTE.items()):
            cb = QCheckBox(nome)
            cb.toggled.connect(lambda marcado, c=chave: self._segmento_marcado(c, marcado))
            self.ag_segmento_cbs[chave] = cb
            grade.addWidget(cb, i // 2, i % 2)
        layout.addLayout(grade)

    def _segmento_marcado(self, chave: str, marcado: bool) -> None:
        """Impede marcar mais de MAX_SEGMENTOS_CSAGENTE segmentos."""
        if marcado and len(self._get_segmentos_csagente()) > MAX_SEGMENTOS_CSAGENTE:
            self.ag_segmento_cbs[chave].setChecked(False)
            QMessageBox.information(self, 'Info', f'Escolha no máximo {MAX_SEGMENTOS_CSAGENTE} segmentos.')

    def _get_segmentos_csagente(self) -> List[str]:
        """Chaves dos segmentos marcados, na ordem de SEGMENTOS_CSAGENTE."""
        return [chave for chave, cb in self.ag_segmento_cbs.items() if cb.isChecked()]

    def _set_segmentos_csagente(self, segmentos: Any) -> None:
        """Marca só os segmentos informados; chave desconhecida é ignorada."""
        marcar = set(segmentos or [])
        for chave, cb in self.ag_segmento_cbs.items():
            cb.blockSignals(True)
            cb.setChecked(chave in marcar)
            cb.blockSignals(False)

    def _validar_usuario_digitado(self, raw: str) -> str:
        """Validação ao adicionar um usuário na lista: avisa e descarta se inválido."""
        nome = raw.strip()
        if ',' in nome:
            QMessageBox.information(self, 'Info', 'O nome do usuário não pode conter vírgula.')
            return ''
        if len(nome) > MAX_USUARIO_CSAGENTE:
            QMessageBox.information(self, 'Info', f'O nome do usuário deve ter no máximo {MAX_USUARIO_CSAGENTE} caracteres.')
            return ''
        return nome

    def _get_tipo_csagente(self) -> str:
        for tipo, rb in self.ag_tipo_rbs.items():
            if rb.isChecked():
                return tipo
        return ''

    def _set_tipo_csagente(self, tipo: str) -> None:
        """Marca o tipo informado; tipo vazio/desconhecido deixa nenhum marcado."""
        if tipo in self.ag_tipo_rbs:
            self.ag_tipo_rbs[tipo].setChecked(True)
            return
        # Em grupo exclusivo não dá para desmarcar diretamente
        self.ag_tipo_group.setExclusive(False)
        for rb in self.ag_tipo_rbs.values():
            rb.setChecked(False)
        self.ag_tipo_group.setExclusive(True)

    @staticmethod
    def _preencher_lista_simples(list_widget: QListWidget, valores: List[str]) -> None:
        """Repovoa uma lista não pareada de `_build_list_editor` (ex.: usuários)."""
        list_widget.clear()
        for valor in valores:
            item = QListWidgetItem(valor)
            item.setData(Qt.UserRole, {'valor': valor, 'nome': ''})
            list_widget.addItem(item)

    def _popular_campos_csagente(self, dados: dict) -> None:
        """Preenche a aba CSAgente a partir de um payload de .key ou de um registro do banco."""
        tipo = dados.get('tipo_licenca') or ''
        self._set_tipo_csagente(tipo)
        self.ag_sql_servidor_edit.setText(dados.get('sql_servidor') or '')
        self.ag_sql_banco_edit.setText(dados.get('sql_banco') or '')

        cnpjs = dados.get('cnpjs') or []
        self._preencher_lista_pareada(self.ag_cnpj_list, cnpjs, dados.get('nomes') or [])
        # Chave do registro no banco (cnpj, tipo) — para detectar troca de CNPJs/tipo ao salvar
        self.ag_chave_original = (','.join(cnpjs), tipo) if cnpjs and tipo else None
        qtde = dados.get('qtde_cnpjs')
        self.ag_qtde_cnpj_spin.setValue(max(1, qtde if qtde is not None else len(cnpjs)))

        self._set_segmentos_csagente(dados.get('segmentos'))

        usuarios = dados.get('usuarios') or []
        self._preencher_lista_simples(self.ag_usuario_list, usuarios)
        qtde_u = dados.get('qtde_usuarios')
        self.ag_qtde_usuario_spin.setValue(max(1, qtde_u if qtde_u is not None else len(usuarios)))

        # "Sem validade" vai para o token como 9999-12-31 (mesmo padrão do CSColetor)
        vt = str(dados.get('validade') or '')
        self._aplicar_validade(self.ag_validade, self.ag_sem_validade_cb, '' if vt.startswith('9999-12-31') else vt)

        ge = dados.get('gerado_em')
        self.ag_gerado_em_label.setText(f'Gerado em: {ge}' if ge else '')

    def new_license_csagente(self) -> None:
        """Limpa a aba CSAgente para uma licença nova."""
        self._set_tipo_csagente('')
        self.ag_sql_servidor_edit.setText('')
        self.ag_sql_banco_edit.setText('')
        self.ag_cnpj_list.clear()
        self.ag_qtde_cnpj_spin.setValue(1)
        self.ag_usuario_list.clear()
        self.ag_qtde_usuario_spin.setValue(1)
        self._set_segmentos_csagente([])
        self.ag_sem_validade_cb.setChecked(False)
        self.ag_validade.setEnabled(True)
        self.ag_validade.setDate(QDate.currentDate())
        self.ag_ativa_cb.setChecked(True)
        self.ag_gerado_em_label.setText('')
        self.ag_current_path = None
        self.ag_chave_original = None
        QMessageBox.information(self, 'Novo', 'Criando nova licença do CSAgente — preencha os campos e clique em Salvar.')

    def load_license_csagente(self) -> None:
        """Carrega um .key do CSAgente na aba. Recusa licença de outro aplicativo."""
        path, _ = QFileDialog.getOpenFileName(self, 'Abrir licença do CSAgente', '', 'License files (*.key);;All files (*)')
        if not path:
            return
        try:
            payload, _token = carregar_licenca_de_arquivo(path)
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao carregar: {e}')
            return

        if payload.get('aplicativo') != APLICATIVO_CSAGENTE:
            QMessageBox.warning(
                self, 'Não é licença do CSAgente',
                'Este arquivo não é uma licença do CSAgente.\nAbra-o na aba "Licença CSColetor".'
            )
            return

        self._popular_campos_csagente(payload)
        self.ag_current_path = path
        QMessageBox.information(self, 'OK', 'Licença do CSAgente carregada com sucesso.')

    def save_license_csagente(self) -> None:
        """Gera o token do CSAgente, grava o .key e registra no banco CSAgente."""
        qtde_cnpjs = self.ag_qtde_cnpj_spin.value()
        if self.ag_cnpj_list.count() != qtde_cnpjs:
            QMessageBox.warning(
                self, 'Quantidade de CNPJs inválida',
                f'A quantidade informada ({qtde_cnpjs}) não corresponde ao número de CNPJs '
                f'cadastrados na lista ({self.ag_cnpj_list.count()}).'
            )
            return

        qtde_usuarios = self.ag_qtde_usuario_spin.value()
        if self.ag_usuario_list.count() != qtde_usuarios:
            QMessageBox.warning(
                self, 'Quantidade de usuários inválida',
                f'A quantidade informada ({qtde_usuarios}) não corresponde ao número de usuários '
                f'cadastrados na lista ({self.ag_usuario_list.count()}).'
            )
            return

        tipo = self._get_tipo_csagente()
        cnpjs, nomes = self._itens_pareados(self.ag_cnpj_list)
        usuarios, _ = self._itens_pareados(self.ag_usuario_list)
        validade = self._ler_validade(self.ag_validade, self.ag_sem_validade_cb)
        sql_servidor = self.ag_sql_servidor_edit.text().strip()
        sql_banco = self.ag_sql_banco_edit.text().strip()
        nome_cliente = ','.join(nomes)
        segmentos = self._get_segmentos_csagente()

        # Valida os dados gerando o token antes de pedir o caminho do arquivo
        try:
            token = gerar_licenca_csagente(
                cnpjs, usuarios, validade or '9999-12-31', nomes, sql_servidor, sql_banco, tipo,
                segmentos=segmentos,
            )
        except ValueError as e:
            QMessageBox.warning(self, 'Dados inválidos', str(e))
            return

        cnpjs_str = ','.join(cnpjs)
        path = self.ag_current_path
        chave_anterior = self.ag_chave_original
        if chave_anterior and chave_anterior[1] != tipo:
            # Tipo trocado numa licença carregada: o cliente pode ter as duas licenças,
            # então pergunta se esta substitui a do tipo anterior ou é uma licença nova.
            tipo_ant = chave_anterior[1]
            resp = QMessageBox.question(
                self, 'Tipo de licença alterado',
                f'A licença carregada é do tipo "{tipo_ant}" e você selecionou "{tipo}".\n\n'
                f'Sim: substituir a licença "{tipo_ant}" deste cliente (o registro dela é apagado no banco).\n'
                f'Não: criar uma licença "{tipo}" nova e manter a "{tipo_ant}".',
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if resp == QMessageBox.Cancel:
                return
            if resp == QMessageBox.No:
                chave_anterior = None
            # O nome do arquivo inclui o tipo: vira um arquivo novo
            path = None

        # Grava sempre na pasta de licenças do CSAgente, com o nome padrão (cliente + tipo)
        path = self._caminho_na_pasta_licencas(LICENCAS_DIR_CSAGENTE, nome_arquivo_licenca_csagente(nomes, tipo), path)
        if not path:
            return

        meta = {
            'tipo_licenca': tipo,
            'cnpjs': cnpjs,
            'nomes': nomes,
            'usuarios': usuarios,
            'segmentos': segmentos,
            'nome_cliente': nome_cliente,
            'validade': validade,
            'sql_servidor': sql_servidor,
            'sql_banco': sql_banco,
        }
        try:
            salvar_licenca_csagente(token, path, meta, qtde_cnpjs=qtde_cnpjs, qtde_usuarios=qtde_usuarios)
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao salvar: {e}')
            return
        self.ag_current_path = path

        try:
            registrar_licenca_csagente(
                cnpjs_str, token, validade, self.ag_ativa_cb.isChecked(),
                nome_cliente, sql_servidor, sql_banco,
                tipo_licenca=tipo,
                usuarios_str=','.join(usuarios),
                qtde_usuarios=qtde_usuarios,
                chave_anterior=chave_anterior,
            )
            self.ag_chave_original = (cnpjs_str, tipo)
            msg = f'Licença salva em: {path}\n\n✓ Licença registrada no banco CSAgente.'
        except Exception as e:
            msg = f'Licença salva em: {path}\n\n⚠ Aviso: falha ao registrar no banco CSAgente: {e}'
        QMessageBox.information(self, 'OK', msg)
        self._abrir_pasta_licencas(path)

    def _carregar_cliente_csagente_do_painel(self, row: int, column: int) -> None:
        """Duplo clique em 'Clientes CSAgente' carrega o registro na aba CSAgente.

        A tabela do banco CSAgente já tem os campos da licença, então não
        precisa do arquivo .key. Os segmentos não têm coluna própria: vêm do
        token gravado no registro (sem conferir a validade, que pode ter vencido).
        """
        item = self.clientes_csagente_table.item(row, 0)
        dados = item.data(Qt.UserRole) if item else None
        if not dados:
            return
        registro = dict(zip(dados['columns'], dados['row']))

        def _lista(valor: Any) -> List[str]:
            return [v.strip() for v in str(valor or '').split(',') if v.strip()]

        cnpjs = _lista(registro.get('cnpj'))
        validade = registro.get('validade')
        try:
            segmentos = verificar_licenca(registro.get('token') or '', validar_validade=False).get('segmentos') or []
        except Exception:
            segmentos = []
        self._popular_campos_csagente({
            'segmentos': segmentos,
            'tipo_licenca': registro.get('tipo_licenca') or '',
            'cnpjs': cnpjs,
            'nomes': resolver_nomes(cnpjs, None, registro.get('nome_cliente') or ''),
            'usuarios': _lista(registro.get('usuarios')),
            'qtde_usuarios': registro.get('qtde_usuarios'),
            'validade': validade.isoformat() if hasattr(validade, 'isoformat') else (validade or ''),
            'sql_servidor': registro.get('sql_servidor'),
            'sql_banco': registro.get('sql_banco'),
        })
        self.ag_ativa_cb.setChecked(bool(registro.get('ativo', True)))
        # Não veio de um arquivo local — "Salvar licença" deve pedir um caminho novo.
        self.ag_current_path = None

        self.tabs.setCurrentWidget(self.csagente_tab)
        nome = registro.get('nome_cliente') or ''
        QMessageBox.information(self, 'OK', f'Licença CSAgente de "{nome}" carregada do banco com sucesso.')

    def _setup_painel_coletor_tab(self) -> QWidget:
        """Painel do CSColetor, somente leitura, com os dados do banco Neon do coletor.

        Sub-abas para `clientes` (licenças) e `activation_tokens` (tokens
        avulsos), cada uma em uma tabela ordenável por coluna.
        """
        painel_page = QWidget()
        outer = QVBoxLayout(painel_page)
        self.painel_subtabs = QTabWidget()
        outer.addWidget(self.painel_subtabs)

        self.painel_subtabs.addTab(self._build_clientes_subtab(), 'Licenças')
        self.painel_subtabs.addTab(self._build_tokens_subtab(), 'Tokens de Ativação')
        return painel_page

    def _build_clientes_csagente_subtab(self) -> QWidget:
        """Painel do CSAgente: licenças gravadas no banco CSAgente e acessos do mcp-sql (somente leitura)."""
        page = QWidget()
        outer = QVBoxLayout(page)
        subtabs = QTabWidget()
        outer.addWidget(subtabs)
        subtabs.addTab(self._build_licencas_csagente_lista(), 'Licenças')
        subtabs.addTab(self._build_acessos_csagente_subtab(), 'Acessos do mcp-sql')
        subtabs.addTab(self._build_perfis_csagente_subtab(), 'Perfis do mcp-sql')
        return page

    def _build_acessos_csagente_subtab(self) -> QWidget:
        """Versão do mcp-sql e último uso de cada usuário em cada CNPJ (gravados pela CSAPI, migration v6)."""
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        btn_refresh = QPushButton('Atualizar')
        btn_refresh.clicked.connect(lambda: self._reload_acessos_csagente_table(avisar=True))
        row.addWidget(btn_refresh)
        self.acessos_csagente_status = QLabel('')
        row.addWidget(self.acessos_csagente_status)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(QLabel('Gravado a cada verificação diária da licença do mcp-sql. "Dias sem uso" alto: o '
                                'usuário parou de usar; "Versão" antiga: o cliente precisa atualizar o pacote.'))
        self.acessos_csagente_table = self._build_readonly_table()
        layout.addWidget(self.acessos_csagente_table)
        self._reload_acessos_csagente_table(avisar=False)
        return page

    def _reload_acessos_csagente_table(self, avisar: bool = True) -> None:
        try:
            colunas, linhas = listar_acessos_csagente()
        except Exception as e:
            texto = str(e)
            if 'csagente_acessos' in texto and ('does not exist' in texto or 'não existe' in texto):
                texto = 'tabela csagente_acessos não existe: execute a migration_csagente_v6.sql no banco CSAgente'
            self.acessos_csagente_status.setText(f'⚠ {texto}')
            if avisar:
                QMessageBox.critical(self, 'Erro', f'Falha ao consultar os acessos do mcp-sql: {texto}')
            return
        self.acessos_csagente_status.setText(f'{len(linhas)} acesso(s)')
        self._populate_table(self.acessos_csagente_table, colunas, linhas)

    def _build_perfis_csagente_subtab(self) -> QWidget:
        """Perfis do mcp-sql em uso (servidor SQL e banco de cada licença), gravados pela CSAPI (migration v7)."""
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        btn_refresh = QPushButton('Atualizar')
        btn_refresh.clicked.connect(lambda: self._reload_perfis_csagente_table(avisar=True))
        row.addWidget(btn_refresh)
        self.perfis_csagente_status = QLabel('')
        row.addWidget(self.perfis_csagente_status)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(QLabel('Um perfil por servidor SQL e banco, gravado a cada verificação diária da licença do '
                                'mcp-sql. "Dias sem uso" alto: o perfil foi removido ou parou de ser usado.'))
        self.perfis_csagente_table = self._build_readonly_table()
        layout.addWidget(self.perfis_csagente_table)
        self._reload_perfis_csagente_table(avisar=False)
        return page

    def _reload_perfis_csagente_table(self, avisar: bool = True) -> None:
        try:
            colunas, linhas = listar_perfis_csagente()
        except Exception as e:
            texto = str(e)
            if 'csagente_perfis' in texto and ('does not exist' in texto or 'não existe' in texto):
                texto = 'tabela csagente_perfis não existe: execute a migration_csagente_v7.sql no banco CSAgente'
            self.perfis_csagente_status.setText(f'⚠ {texto}')
            if avisar:
                QMessageBox.critical(self, 'Erro', f'Falha ao consultar os perfis do mcp-sql: {texto}')
            return
        self.perfis_csagente_status.setText(f'{len(linhas)} perfil(is)')
        self._populate_table(self.perfis_csagente_table, colunas, linhas)

    def _build_licencas_csagente_lista(self) -> QWidget:
        """Licenças gravadas no banco CSAgente (somente leitura)."""
        page = QWidget()
        layout = QVBoxLayout(page)

        row = QHBoxLayout()
        btn_refresh = QPushButton('Atualizar')
        btn_refresh.clicked.connect(lambda: self._reload_clientes_csagente_table(avisar=True))
        row.addWidget(btn_refresh)
        self.clientes_csagente_status = QLabel('')
        row.addWidget(self.clientes_csagente_status)
        row.addStretch(1)
        layout.addLayout(row)

        self.clientes_csagente_table = self._build_readonly_table()
        self.clientes_csagente_table.cellDoubleClicked.connect(self._carregar_cliente_csagente_do_painel)
        layout.addWidget(self.clientes_csagente_table)

        # Na abertura do app, falha (ex.: URL ainda não configurada) só aparece no status, sem popup
        self._reload_clientes_csagente_table(avisar=False)
        return page

    def _reload_clientes_csagente_table(self, avisar: bool = True) -> None:
        try:
            colunas, linhas = listar_clientes_csagente()
        except Exception as e:
            self.clientes_csagente_status.setText(f'⚠ {e}')
            if avisar:
                QMessageBox.critical(self, 'Erro', f'Falha ao consultar clientes do CSAgente: {e}')
            return
        self.clientes_csagente_status.setText(f'{len(linhas)} licença(s)')
        self._populate_table(self.clientes_csagente_table, colunas, linhas)

    # ------------------------------------------------------------------ perguntas prontas (mcp-sql)
    def _setup_perguntas_tab(self) -> QWidget:
        """Publicação das perguntas prontas do mcp-sql no banco CSAgente (tabela csagente_perguntas)."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        layout.addWidget(self._section_caption('Versão publicada'))
        self.perguntas_status = QLabel('')
        self.perguntas_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.perguntas_status)

        row = QHBoxLayout()
        btn_atualizar = QPushButton('Atualizar')
        btn_atualizar.clicked.connect(lambda: self._reload_perguntas(avisar=True))
        row.addWidget(btn_atualizar)
        btn_publicar = QPushButton('Publicar arquivo...')
        btn_publicar.setToolTip('Escolhe um perguntas.json, confere o formato e grava como versão nova')
        btn_publicar.clicked.connect(self._publicar_perguntas)
        row.addWidget(btn_publicar)
        btn_baixar = QPushButton('Baixar versão publicada...')
        btn_baixar.setToolTip('Salva a versão publicada num arquivo, para editar a partir dela')
        btn_baixar.clicked.connect(self._baixar_perguntas)
        row.addWidget(btn_baixar)
        row.addStretch(1)
        layout.addLayout(row)

        nota = QLabel('Os clientes recebem a versão nova na próxima verificação da licença do mcp-sql (ao abrir o '
                      'aplicativo de IA ou na virada do dia). Para voltar atrás, publique de novo o arquivo anterior.')
        nota.setWordWrap(True)
        layout.addWidget(nota)

        self.perguntas_table = self._build_readonly_table()
        layout.addWidget(self.perguntas_table)

        self._perguntas_publicada = None
        self._reload_perguntas(avisar=False)
        return page

    def _reload_perguntas(self, avisar: bool = True) -> None:
        try:
            pub = perguntas_prontas.ler_publicada()
        except Exception as e:
            self.perguntas_status.setText(f'⚠ {e}')
            if avisar:
                QMessageBox.critical(self, 'Erro', f'Falha ao consultar as perguntas publicadas: {e}')
            return
        self._perguntas_publicada = pub
        if pub is None:
            self.perguntas_status.setText('Nenhuma versão publicada.')
            self._populate_table(self.perguntas_table, ['id', 'título', 'categoria', 'área'], [])
            return
        lista = [p for p in pub.dados.get('perguntas') or [] if isinstance(p, dict)]
        quando = perguntas_prontas.data_hora(pub.dados.get('atualizado_em'))
        self.perguntas_status.setText(f'Versão {pub.versao}, publicada em {pub.publicado_em}'
                                      + (f' por {pub.publicado_por}' if pub.publicado_por else '')
                                      + f': {len(lista)} pergunta(s)'
                                      + (f', lista atualizada em {quando}' if quando else '') + '.')
        self._populate_table(self.perguntas_table, ['id', 'título', 'categoria', 'área'],
                             [(p.get('id', ''), p.get('titulo', ''), p.get('categoria') or 'Geral', p.get('area', ''))
                              for p in lista])

    def _publicar_perguntas(self) -> None:
        caminho, _ = QFileDialog.getOpenFileName(self, 'Publicar perguntas prontas', '', 'JSON (*.json)')
        if not caminho:
            return
        try:
            cat, dados = perguntas_prontas.ler_arquivo(caminho)
        except (OSError, perguntas_prontas.PerguntasInvalidas) as e:
            QMessageBox.critical(self, 'Arquivo recusado', f'O arquivo não foi publicado.\n\n{e}')
            return
        try:
            pub = perguntas_prontas.ler_publicada()
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao consultar as perguntas publicadas: {e}')
            return
        novas, alteradas, removidas = perguntas_prontas.comparar(cat, pub.dados if pub else None)
        if pub and not (novas or alteradas or removidas):
            QMessageBox.information(self, 'Perguntas prontas',
                                    f'O arquivo é igual à versão {pub.versao} publicada.\n\n'
                                    f'{perguntas_prontas.resumo_arquivo(cat)}\n'
                                    f'{perguntas_prontas.resumo_publicada(pub)}')
            return

        def _ids(lista):
            return ', '.join(lista[:8]) + (f' e mais {len(lista) - 8}' if len(lista) > 8 else '') if lista else '—'

        proxima = perguntas_prontas.proxima_versao(dados, pub.versao if pub else None)
        datas = perguntas_prontas.resumo_arquivo(cat) + (f'\n{perguntas_prontas.resumo_publicada(pub)}' if pub else '')
        numero = ''
        if pub and cat.versao < proxima:
            numero = (f'\n\nO arquivo diz versão {cat.versao}, mas a última publicada é a {pub.versao}: ela sai como '
                      f'{proxima}. Ponha {proxima} no perguntas_padrao.json do mcp-sql, para o pacote e o banco '
                      'terem o mesmo número.')
        resposta = QMessageBox.question(
            self, 'Publicar perguntas prontas',
            f'Publicar como versão {proxima}, com {len(cat.perguntas)} pergunta(s)?\n\n{datas}{numero}\n\n'
            f'Novas ({len(novas)}): {_ids(novas)}\nAlteradas ({len(alteradas)}): {_ids(alteradas)}\n'
            f'Removidas ({len(removidas)}): {_ids(removidas)}\n\n'
            'Os clientes recebem a versão nova na próxima verificação da licença do mcp-sql.')
        if resposta != QMessageBox.Yes:
            return
        try:
            versao = perguntas_prontas.publicar(dados)
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao publicar: {e}')
            return
        QMessageBox.information(self, 'Perguntas prontas', f'Versão {versao} publicada.')
        self._reload_perguntas(avisar=False)

    def _baixar_perguntas(self) -> None:
        try:
            pub = perguntas_prontas.ler_publicada()
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao consultar as perguntas publicadas: {e}')
            return
        if pub is None:
            QMessageBox.information(self, 'Perguntas prontas', 'Nenhuma versão publicada.')
            return
        caminho, _ = QFileDialog.getSaveFileName(self, 'Salvar perguntas prontas', f'perguntas_v{pub.versao}.json',
                                                 'JSON (*.json)')
        if not caminho:
            return
        dados = {'versao': pub.versao, **{k: v for k, v in pub.dados.items() if k != 'versao'}}
        try:
            with open(caminho, 'w', encoding='utf-8', newline='\n') as f:
                f.write(json.dumps(dados, ensure_ascii=False, indent=2) + '\n')
        except OSError as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao salvar: {e}')
            return
        QMessageBox.information(self, 'Perguntas prontas', f'Versão {pub.versao} salva em {caminho}')

    def _build_readonly_table(self) -> QTableWidget:
        table = QTableWidget()
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSortingEnabled(True)
        table.setAlternatingRowColors(True)
        table.setContextMenuPolicy(Qt.CustomContextMenu)
        table.customContextMenuRequested.connect(lambda pos, t=table: self._show_table_context_menu(t, pos))
        return table

    def _show_table_context_menu(self, table: QTableWidget, pos) -> None:
        item = table.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        copiar = menu.addAction('Copiar valor')
        action = menu.exec(table.viewport().mapToGlobal(pos))
        if action == copiar:
            QApplication.clipboard().setText(item.text())

    def _build_clientes_subtab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        row = QHBoxLayout()
        btn_refresh = QPushButton('Atualizar')
        btn_refresh.clicked.connect(self._reload_clientes_table)
        row.addWidget(btn_refresh)
        row.addStretch(1)
        layout.addLayout(row)

        self.clientes_table = self._build_readonly_table()
        self.clientes_table.cellDoubleClicked.connect(self._carregar_cliente_do_painel)
        layout.addWidget(self.clientes_table)

        self._reload_clientes_table()
        return page

    def _build_tokens_subtab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        row = QHBoxLayout()
        btn_refresh = QPushButton('Atualizar')
        btn_refresh.clicked.connect(self._reload_tokens_table)
        row.addWidget(btn_refresh)
        row.addStretch(1)
        layout.addLayout(row)

        self.tokens_table = self._build_readonly_table()
        layout.addWidget(self.tokens_table)

        self._reload_tokens_table()
        return page

    # Rótulos amigáveis para colunas do banco (painel somente leitura). Colunas
    # sem entrada aqui caem no fallback de `_friendly_columns` (nome original).
    COLUMN_LABELS = {
        'id': 'ID',
        'cnpj': 'CNPJ(s)',
        'idcelular': 'Devices',
        'token': 'Token',
        'token_hash': 'Hash do Token',
        'nome_cliente': 'Cliente',
        'validade': 'Validade',
        'ativo': 'Ativo',
        'sql_servidor': 'Servidor SQL',
        'sql_banco': 'Banco de Dados',
        'perfis_em_uso': 'Perfis em uso',
        'versao_em_uso': 'Versão do MCP em uso',
        'ultimo_acesso_mcp': 'Último acesso ao MCP',
        'segmento': 'Segmento',
        'api_authorization': 'API Token',
        'api_database_url': 'API Database URL',
        'arq_licenca': 'Arquivo de Licença',
        'qtde_cnpjs': 'Qtde. CNPJs',
        'qtde_devices': 'Qtde. Devices',
        'tipo_licenca': 'Tipo de Licença',
        'usuarios': 'Usuários',
        'qtde_usuarios': 'Qtde. Usuários',
        'reginclusao': 'Criado em',
        'dataalteracao': 'Atualizado em',
        'criado_em': 'Criado em',
        'expira_em': 'Expira em',
        'usado_em': 'Usado em',
        'device_id_usado': 'Device Usado',
        'device_id_autorizado': 'Device Autorizado',
        'gerado_por': 'Gerado por',
    }

    @classmethod
    def _friendly_columns(cls, columns: list) -> list:
        return [cls.COLUMN_LABELS.get(c, c) for c in columns]

    def _populate_table(self, table: QTableWidget, columns: list, rows: list) -> None:
        table.setSortingEnabled(False)
        table.clear()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels(self._friendly_columns(columns))
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            # Guarda os valores brutos da linha (não o `str()` de exibição) para
            # permitir reaproveitar o registro depois (ex.: duplo clique em
            # "Clientes" carregando a licença sem precisar do arquivo .key).
            dados_linha = {'columns': columns, 'row': row}
            for c, value in enumerate(row):
                display = '' if value is None else str(value)
                if isinstance(value, int) and not isinstance(value, bool):
                    item = QTableWidgetItem()
                    item.setData(Qt.EditRole, value)  # ordena como número (ex.: dias sem uso)
                else:
                    item = QTableWidgetItem(display)
                item.setToolTip(display)
                item.setData(Qt.UserRole, dados_linha)
                table.setItem(r, c, item)
        table.resizeColumnsToContents()
        for c in range(len(columns)):
            if table.columnWidth(c) > 320:
                table.setColumnWidth(c, 320)
        table.setSortingEnabled(True)

    def _reload_clientes_table(self) -> None:
        try:
            colunas, linhas = listar_clientes()
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao consultar clientes: {e}')
            return
        self._populate_table(self.clientes_table, colunas, linhas)

    def _carregar_cliente_do_painel(self, row: int, column: int) -> None:
        """Duplo clique num registro de 'Clientes' carrega a licença na aba de gerenciamento.

        Reaproveita o conteúdo completo do `.key` já salvo em `clientes.arq_licenca`
        (gravado por `save_license` a cada salvamento), sem precisar do arquivo em disco.
        """
        item = self.clientes_table.item(row, 0)
        dados = item.data(Qt.UserRole) if item else None
        if not dados:
            return
        registro = dict(zip(dados['columns'], dados['row']))

        arq_licenca = registro.get('arq_licenca')
        if not arq_licenca:
            QMessageBox.warning(
                self, 'Licença não disponível',
                'Este registro não tem o conteúdo da licença salvo no banco '
                '(campo arq_licenca vazio) e não pode ser carregado por aqui.\n\n'
                'Carregue o arquivo .key correspondente manualmente em "Carregar".'
            )
            return

        try:
            payload, token = carregar_licenca_de_conteudo(arq_licenca)
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao carregar licença do banco: {e}')
            return

        self._popular_campos_de_payload(payload)
        # 'ativo' só existe na tabela do banco, não no envelope .key.
        self.ativa_cb.setChecked(bool(registro.get('ativo', True)))
        # Não veio de um arquivo local — "Salvar licença" deve pedir um caminho novo.
        self.current_path = None

        self.tabs.setCurrentWidget(self.coletor_tab)
        nome = payload.get('nome_cliente') or registro.get('nome_cliente') or ''
        QMessageBox.information(self, 'OK', f'Licença de "{nome}" carregada do banco com sucesso.')

    def _reload_tokens_table(self) -> None:
        try:
            colunas, linhas = listar_activation_tokens()
        except Exception as e:
            QMessageBox.critical(self, 'Erro', f'Falha ao consultar tokens de ativação: {e}')
            return
        self._populate_table(self.tokens_table, colunas, linhas)


def main():
    """Inicializa a aplicação Qt e exibe a janela principal.

    Uso: executar este módulo para abrir a interface gráfica.
    """
    app = QApplication(sys.argv)
    apply_theme(app)
    w = LicencaWindow()
    w.setMinimumSize(880, 560)
    w.showMaximized()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()

