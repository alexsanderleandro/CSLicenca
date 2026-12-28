"""
Perguntas prontas do mcp-sql: validação e publicação no banco CSAgente
=======================================================================
A CEOSoftware mantém um arquivo perguntas.json com as perguntas que o mcp-sql mostra no aplicativo de IA (menu
de prompts e ferramenta perguntas_prontas). A aba "Perguntas prontas" do CSLicenca publica o arquivo: cada
publicação grava uma versão nova em csagente_perguntas (migration_csagente_v5.sql) e a CSAPI a entrega aos
clientes na verificação diária da licença.

Numeração: a publicação usa o maior número entre a última versão publicada + 1 e o `versao` do arquivo. O pacote
do mcp-sql leva o arquivo com esse número para as máquinas, e o MCP só aceita da CSAPI uma versão maior que a
sua: ao mudar o conteúdo, suba o `versao` do arquivo, e ele vira o número publicado. `atualizado_em` (data e hora
da última mudança) aparece na comparação com a versão publicada.

A validação abaixo é uma CÓPIA da do mcp-sql (mcpsql/perguntas.py, de MAX_BYTES até validar): mantenha as duas
iguais. AREAS_ERP são as chaves de mcpsql/areas_erp.json do mcp-sql: atualize quando o dicionário mudar.
"""

from __future__ import annotations

import getpass
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from licenca import SEGMENTOS_CSAGENTE, _exec_db_statements, _fetch_all, _get_csagente_dsn

AREAS_ERP = (
    'contas_receber', 'contas_pagar', 'caixa_bancos', 'cobranca', 'cheques', 'resultado_financeiro',
    'notas_saida', 'pedidos_venda', 'orcamentos', 'vendas', 'comissoes', 'notas_entrada', 'compras',
    'estoque_saldo', 'estoque_movimento', 'estoque_lotes', 'estoque_inventario', 'fiscal', 'contabilidade',
    'pessoal', 'clientes', 'cad_fornecedor_produto', 'cad_produtos', 'cad_precos', 'cad_vendedores',
    'cad_pagamento', 'cad_financeiros', 'cad_fiscais', 'cad_transportadores', 'cad_motoristas', 'cad_veiculos',
    'cad_contratos',
)

MAX_BYTES = 256 * 1024
MAX_PERGUNTAS = 200
MAX_ARGUMENTOS = 5
MAX_TITULO = 80
MAX_CATEGORIA = 40
MAX_TEXTO = 2000
MAX_DESCRICAO_ARG = 120
MAX_PADRAO_ARG = 80
RE_ID = re.compile(r"^[a-z0-9_]{1,48}$")
RE_ARG = re.compile(r"^[a-z0-9_]{1,32}$")
RE_MARCADOR = re.compile(r"\{([^{}]*)\}")
NAO_INFORMADO = "(não informado)"
RE_SEGMENTO = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_SEGMENTOS = 20            # segmentos descritos no topo da lista
MAX_SEGMENTOS_PERGUNTA = 10   # segmentos marcados numa pergunta
MAX_NOME_SEGMENTO = 60
MAX_ORIENTACAO = 1200


class PerguntasInvalidas(ValueError):
    """Lista de perguntas fora do formato (a mensagem diz o que corrigir)."""


@dataclass(frozen=True)
class Argumento:
    """Um campo preenchível de uma pergunta pronta (ex.: "período"), mostrado como formulário pelo aplicativo
    de IA quando `obrigatorio` ou com `padrao` quando deixado em branco."""
    nome: str
    descricao: str = ""
    obrigatorio: bool = False
    padrao: str = ""


@dataclass(frozen=True)
class Pergunta:
    """Uma pergunta pronta da lista: `texto` é o modelo com marcadores ({periodo}), preenchidos por `montar`."""
    id: str
    titulo: str
    categoria: str
    texto: str
    area: str = ""
    argumentos: Tuple[Argumento, ...] = ()
    segmentos: Tuple[str, ...] = ()  # vazio = pergunta geral, para todos os segmentos

    def montar(self, valores: Optional[Dict[str, Any]] = None) -> str:
        """Texto com os argumentos trocados; o vazio usa o `padrao` do argumento. Levanta ValueError se faltar um
        obrigatório."""
        valores = valores or {}
        finais: Dict[str, str] = {}
        for a in self.argumentos:
            v = str(valores.get(a.nome) or "").strip()
            if not v and a.obrigatorio:
                raise ValueError(f"Informe {a.nome}" + (f" ({a.descricao})" if a.descricao else "") + ".")
            finais[a.nome] = v or a.padrao or NAO_INFORMADO
        return RE_MARCADOR.sub(lambda m: finais.get(m.group(1), m.group(0)), self.texto)

    def resumo(self) -> str:
        """Texto com os marcadores no lugar ({periodo} vira 'periodo'), para descrições curtas."""
        return RE_MARCADOR.sub(lambda m: m.group(1), self.texto)


@dataclass(frozen=True)
class Segmento:
    """Um ramo de atividade descrito na lista: `orientacao` diz à IA como ler os dados desse ramo."""
    chave: str
    nome: str
    orientacao: str = ""


@dataclass(frozen=True)
class Catalogo:
    """A lista de perguntas prontas lida (ou vazia, em VAZIO), com `ids` pronto para busca por `pergunta`."""
    versao: int
    perguntas: Tuple[Pergunta, ...] = ()
    atualizado_em: str = ""
    origem: str = ""  # caminho do arquivo lido ("" = nenhuma lista válida)
    ids: Dict[str, Pergunta] = field(default_factory=dict, compare=False, repr=False)
    segmentos: Tuple[Segmento, ...] = ()

    def pergunta(self, id_: str) -> Optional[Pergunta]:
        """A pergunta com este id, ou None se não existir na lista."""
        return self.ids.get(id_)

    def segmento(self, chave: str) -> Optional[Segmento]:
        """O segmento com esta chave, ou None se a lista não o descrever."""
        return next((s for s in self.segmentos if s.chave == chave), None)


VAZIO = Catalogo(0)


# ------------------------------------------------------------------ validação
def _texto(valor: Any, campo: str, maximo: int, obrigatorio: bool = True) -> str:
    """Confere e devolve `valor` como texto não vazio (salvo se `obrigatorio=False`) até `maximo` caracteres;
    levanta PerguntasInvalidas, citando `campo`, se o formato ou o tamanho não servirem."""
    if valor is None and not obrigatorio:
        return ""
    if not isinstance(valor, str):
        raise PerguntasInvalidas(f"{campo}: precisa ser texto.")
    valor = valor.strip()
    if obrigatorio and not valor:
        raise PerguntasInvalidas(f"{campo}: não pode ficar vazio.")
    if len(valor) > maximo:
        raise PerguntasInvalidas(f"{campo}: até {maximo} caracteres (tem {len(valor)}).")
    return valor


def _argumentos(valor: Any, onde: str) -> Tuple[Argumento, ...]:
    """Valida a lista de argumentos de uma pergunta (até MAX_ARGUMENTOS) e devolve as tuplas Argumento;
    levanta PerguntasInvalidas, citando `onde`, se o formato não servir."""
    if valor is None:
        return ()
    if not isinstance(valor, list):
        raise PerguntasInvalidas(f"{onde}.argumentos: precisa ser uma lista.")
    if len(valor) > MAX_ARGUMENTOS:
        raise PerguntasInvalidas(f"{onde}.argumentos: até {MAX_ARGUMENTOS} argumentos.")
    saida: List[Argumento] = []
    for i, a in enumerate(valor, 1):
        lugar = f"{onde}.argumentos[{i}]"
        if not isinstance(a, dict):
            raise PerguntasInvalidas(f"{lugar}: precisa ser um objeto.")
        nome = a.get("nome")
        if not isinstance(nome, str) or not RE_ARG.match(nome):
            raise PerguntasInvalidas(f"{lugar}.nome: use só letras minúsculas sem acento, números e _ (até 32).")
        if any(x.nome == nome for x in saida):
            raise PerguntasInvalidas(f"{lugar}.nome: '{nome}' repetido.")
        obrigatorio = a.get("obrigatorio", False)
        if not isinstance(obrigatorio, bool):
            raise PerguntasInvalidas(f"{lugar}.obrigatorio: use true ou false.")
        saida.append(Argumento(nome, _texto(a.get("descricao"), f"{lugar}.descricao", MAX_DESCRICAO_ARG, False),
                               obrigatorio, _texto(a.get("padrao"), f"{lugar}.padrao", MAX_PADRAO_ARG, False)))
    return tuple(saida)


def _segmentos(valor: Any, chaves_validas: Optional[Iterable[str]]) -> Tuple[Segmento, ...]:
    """Valida o objeto `segmentos` do topo da lista ({chave: {nome, orientacao}}). `chaves_validas`: as do
    CSLicenca, na publicação (chave desconhecida é recusada); no MCP, sem elas, só o formato é conferido."""
    if valor is None:
        return ()
    if not isinstance(valor, dict):
        raise PerguntasInvalidas("segmentos: precisa ser um objeto {chave: {nome, orientacao}}.")
    if len(valor) > MAX_SEGMENTOS:
        raise PerguntasInvalidas(f"segmentos: até {MAX_SEGMENTOS} (tem {len(valor)}).")
    validas = set(chaves_validas) if chaves_validas is not None else None
    saida: List[Segmento] = []
    for chave, s in valor.items():
        lugar = f"segmentos.{chave}"
        if not RE_SEGMENTO.match(chave):
            raise PerguntasInvalidas(f"{lugar}: use só letras minúsculas sem acento, números e _ (até 40).")
        if validas is not None and chave not in validas:
            raise PerguntasInvalidas(f"{lugar}: segmento que não existe no CSLicenca.")
        if not isinstance(s, dict):
            raise PerguntasInvalidas(f"{lugar}: precisa ser um objeto com nome e orientacao.")
        saida.append(Segmento(chave, _texto(s.get("nome"), f"{lugar}.nome", MAX_NOME_SEGMENTO),
                              _texto(s.get("orientacao"), f"{lugar}.orientacao", MAX_ORIENTACAO, False)))
    return tuple(saida)


def _segmentos_pergunta(valor: Any, onde: str, descritos: Iterable[str]) -> Tuple[str, ...]:
    """Valida a lista `segmentos` de uma pergunta: cada chave precisa estar descrita no topo da lista."""
    if valor is None:
        return ()
    if not isinstance(valor, list) or not all(isinstance(s, str) for s in valor):
        raise PerguntasInvalidas(f"{onde}.segmentos: precisa ser uma lista de chaves.")
    if not valor:
        raise PerguntasInvalidas(f"{onde}.segmentos: lista vazia (tire o campo para a pergunta valer para todos).")
    if len(valor) > MAX_SEGMENTOS_PERGUNTA:
        raise PerguntasInvalidas(f"{onde}.segmentos: até {MAX_SEGMENTOS_PERGUNTA}.")
    if len(set(valor)) != len(valor):
        raise PerguntasInvalidas(f"{onde}.segmentos: segmento repetido.")
    faltam = [s for s in valor if s not in set(descritos)]
    if faltam:
        raise PerguntasInvalidas(f"{onde}.segmentos: '{faltam[0]}' não está descrito em segmentos, no topo da lista.")
    return tuple(valor)


def validar(dados: Any, areas: Optional[Iterable[str]] = None, origem: str = "",
            chaves_segmento: Optional[Iterable[str]] = None) -> Catalogo:
    """Confere o formato e devolve o catálogo. `areas`: chaves válidas de areas_erp.json (na publicação a área
    desconhecida é recusada; no MCP, sem `areas`, ela só esconde a pergunta). `chaves_segmento`: as chaves de
    segmento do CSLicenca, na publicação. Levanta PerguntasInvalidas."""
    if not isinstance(dados, dict):
        raise PerguntasInvalidas("o arquivo precisa ser um objeto JSON com 'versao' e 'perguntas'.")
    versao = dados.get("versao")
    if not isinstance(versao, int) or isinstance(versao, bool) or versao < 1:
        raise PerguntasInvalidas("versao: precisa ser um número inteiro a partir de 1.")
    lista = dados.get("perguntas")
    if not isinstance(lista, list):
        raise PerguntasInvalidas("perguntas: precisa ser uma lista.")
    if len(lista) > MAX_PERGUNTAS:
        raise PerguntasInvalidas(f"perguntas: até {MAX_PERGUNTAS} (tem {len(lista)}).")
    validas = set(areas) if areas is not None else None
    segmentos = _segmentos(dados.get("segmentos"), chaves_segmento)
    descritos = [s.chave for s in segmentos]
    perguntas: List[Pergunta] = []
    ids: Dict[str, Pergunta] = {}
    for i, p in enumerate(lista, 1):
        onde = f"perguntas[{i}]"
        if not isinstance(p, dict):
            raise PerguntasInvalidas(f"{onde}: precisa ser um objeto.")
        id_ = p.get("id")
        if not isinstance(id_, str) or not RE_ID.match(id_):
            raise PerguntasInvalidas(f"{onde}.id: use só letras minúsculas sem acento, números e _ (até 48).")
        onde = f"pergunta '{id_}'"
        if id_ in ids:
            raise PerguntasInvalidas(f"{onde}: id repetido.")
        area = _texto(p.get("area"), f"{onde}.area", 60, False)
        if area and validas is not None and area not in validas:
            raise PerguntasInvalidas(f"{onde}.area: '{area}' não existe no dicionário de áreas do ERP.")
        args = _argumentos(p.get("argumentos"), onde)
        texto = _texto(p.get("texto"), f"{onde}.texto", MAX_TEXTO)
        marcadores = set(RE_MARCADOR.findall(texto))
        nomes = {a.nome for a in args}
        if marcadores - nomes:
            raise PerguntasInvalidas(f"{onde}.texto: {{{sorted(marcadores - nomes)[0]}}} não está nos argumentos.")
        if nomes - marcadores:
            raise PerguntasInvalidas(f"{onde}.argumentos: '{sorted(nomes - marcadores)[0]}' não aparece no texto.")
        perg = Pergunta(id_, _texto(p.get("titulo"), f"{onde}.titulo", MAX_TITULO),
                        _texto(p.get("categoria") or "Geral", f"{onde}.categoria", MAX_CATEGORIA), texto, area, args,
                        _segmentos_pergunta(p.get("segmentos"), onde, descritos))
        perguntas.append(perg)
        ids[id_] = perg
    return Catalogo(versao, tuple(perguntas), _texto(dados.get("atualizado_em"), "atualizado_em", 30, False),
                    origem, ids, segmentos)


# ------------------------------------------------------------------ arquivo e banco
def ler_arquivo(caminho: str) -> Tuple[Catalogo, Dict[str, Any]]:
    """(catálogo validado, dados) de um perguntas.json. Levanta PerguntasInvalidas ou OSError."""
    with open(caminho, "rb") as f:
        bruto = f.read()
    if len(bruto) > MAX_BYTES:
        raise PerguntasInvalidas(f"arquivo maior que {MAX_BYTES // 1024} KB.")
    try:
        dados = json.loads(bruto.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise PerguntasInvalidas(f"JSON inválido: {e}") from e
    if isinstance(dados, dict) and "versao" not in dados:
        dados = {"versao": 1, **dados}  # a versão é definida na publicação
    return validar(dados, AREAS_ERP, chaves_segmento=SEGMENTOS_CSAGENTE), dados


@dataclass(frozen=True)
class Publicada:
    versao: int
    publicado_em: str
    publicado_por: str
    dados: Dict[str, Any]


def ler_publicada() -> Optional[Publicada]:
    """Versão vigente no banco CSAgente (None se nada foi publicado). Levanta RuntimeError ou erro do banco."""
    _, linhas = _fetch_all("SELECT versao, conteudo::text, publicado_em, publicado_por FROM csagente_perguntas "
                           "ORDER BY versao DESC LIMIT 1;", dsn=_get_csagente_dsn())
    if not linhas:
        return None
    versao, conteudo, quando, quem = linhas[0]
    return Publicada(int(versao), quando.strftime("%d/%m/%Y %H:%M") if quando else "", quem or "",
                     json.loads(conteudo))


def comparar(novo: Catalogo, anterior: Optional[Dict[str, Any]]) -> Tuple[List[str], List[str], List[str]]:
    """(novas, alteradas, removidas): ids das perguntas em relação à versão publicada. Os segmentos descritos
    no topo da lista entram como 'segmento:<chave>', para uma mudança só na orientação também contar."""
    antes: Dict[str, Any] = {}
    seg_antes: Dict[str, Any] = {}
    if anterior:
        antes = {p.get("id"): p for p in anterior.get("perguntas") or [] if isinstance(p, dict)}
        if isinstance(anterior.get("segmentos"), dict):
            seg_antes = {f"segmento:{k}": v for k, v in anterior["segmentos"].items()}
    topo = anterior.get("segmentos") if anterior else None
    agora: Dict[str, Any] = {p.id: _como_dict(p) for p in novo.perguntas}
    antes_n: Dict[str, Any] = {i: _normalizar(d, topo) for i, d in antes.items()}
    agora.update({f"segmento:{s.chave}": (s.nome, s.orientacao) for s in novo.segmentos})
    antes_n.update({k: (str((v or {}).get("nome") or "").strip(), str((v or {}).get("orientacao") or "").strip())
                    if isinstance(v, dict) else None for k, v in seg_antes.items()})
    novas = [i for i in agora if i not in antes_n]
    removidas = [i for i in antes_n if i not in agora]
    alteradas = [i for i, d in agora.items() if i in antes_n and d != antes_n[i]]
    return novas, alteradas, removidas


def _como_dict(p: Pergunta) -> Dict[str, Any]:
    return {"titulo": p.titulo, "categoria": p.categoria, "area": p.area, "texto": p.texto,
            "argumentos": [(a.nome, a.descricao, a.obrigatorio, a.padrao) for a in p.argumentos],
            "segmentos": list(p.segmentos)}


def _normalizar(d: Dict[str, Any], segmentos: Any = None) -> Dict[str, Any]:
    try:
        p = validar({"versao": 1, "segmentos": segmentos if isinstance(segmentos, dict) else None,
                     "perguntas": [d]}).perguntas[0]
    except PerguntasInvalidas:
        return {}
    return _como_dict(p)


def proxima_versao(dados: Dict[str, Any], publicada: Optional[int]) -> int:
    """Número da próxima publicação: o maior entre a última publicada + 1 e o `versao` do arquivo. Assim o número
    no banco nunca fica abaixo do que o pacote do mcp-sql já levou às máquinas (o MCP só aceita versão maior).
    É a mesma conta que `publicar` faz no banco, para a tela mostrar o número antes de gravar."""
    arquivo = dados.get("versao")
    if not isinstance(arquivo, int) or isinstance(arquivo, bool):
        arquivo = 1
    return max((publicada or 0) + 1, arquivo)


def data_hora(texto: Any) -> str:
    """'AAAA-MM-DD' ou 'AAAA-MM-DD HH:MM' como 'DD/MM/AAAA' ou 'DD/MM/AAAA HH:MM'. Outro texto sai como veio;
    vazio sai vazio."""
    t = str(texto or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2})(?::\d{2})?)?", t)
    if not m:
        return t
    ano, mes, dia, hora = m.groups()
    return f"{dia}/{mes}/{ano}" + (f" {hora}" if hora else "")


def resumo_arquivo(cat: Catalogo) -> str:
    """Linha com o número e a data e hora do arquivo escolhido, para comparar com a versão publicada."""
    quando = data_hora(cat.atualizado_em)
    return f"Arquivo: versão {cat.versao}, " + (f"atualizado em {quando}." if quando else "sem data de atualização.")


def resumo_publicada(pub: Publicada) -> str:
    """Linha com o número, a data e hora da publicação e a do conteúdo da versão publicada."""
    quando = data_hora((pub.dados or {}).get("atualizado_em"))
    return (f"Publicada: versão {pub.versao}, em {pub.publicado_em}"
            + (f" por {pub.publicado_por}" if pub.publicado_por else "")
            + (f", com a lista atualizada em {quando}" if quando else "") + ".")


def publicar(dados: Dict[str, Any]) -> int:
    """Grava os dados como versão nova e devolve o número dela: o maior entre a última publicada + 1 e o `versao`
    do arquivo (ver proxima_versao), calculado no banco e gravado também dentro do conteúdo."""
    cat = validar(dados, AREAS_ERP, chaves_segmento=SEGMENTOS_CSAGENTE)
    conteudo = {k: v for k, v in dados.items() if k != "versao"}
    _exec_db_statements([(
        "INSERT INTO csagente_perguntas (versao, conteudo, publicado_por) "
        "SELECT v, jsonb_build_object('versao', v) || %s::jsonb, %s "
        "FROM (SELECT greatest(coalesce(max(versao), 0) + 1, %s) AS v FROM csagente_perguntas) n",
        (json.dumps(conteudo, ensure_ascii=False), getpass.getuser(), cat.versao),
    )], dsn=_get_csagente_dsn())
    publicada = ler_publicada()
    return publicada.versao if publicada else 0
