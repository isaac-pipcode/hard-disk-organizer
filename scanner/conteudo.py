"""
Conteúdo do HD: navega pelas pastas e arquivos de um HD a partir do INVENTÁRIO
(manifesto_<etiqueta>.jsonl) — nunca do disco. Por isso funciona:

  * DURANTE a varredura: o scan grava o manifesto linha a linha, e aqui só as
    linhas novas são lidas a cada atualização (o HD antigo não recebe nenhuma
    leitura a mais competindo com a varredura);
  * depois dela, com o HD desligado, e no computador do gestor (pacote importado).

O índice de cada manifesto fica em memória e é atualizado de forma incremental
(pela posição já lida no arquivo). Se o manifesto for reescrito — "Completar
dados" troca o arquivo inteiro —, o índice é refeito do zero.
"""
import sys
import json
import time
import threading
from pathlib import Path

import nomes
from relatorio import resumo_midia
from scan import EXT_IMAGEM, EXT_VIDEO_AUDIO

EXT_AUDIO = {"wav", "aif", "aiff", "mp3", "flac", "m4a", "aac", "bwf", "ac3", "ogg"}
EXT_DOCUMENTO = {"pdf", "doc", "docx", "odt", "rtf", "txt", "xls", "xlsx", "ods", "csv",
                 "ppt", "pptx", "odp", "md", "pages", "key", "numbers"}
TIPOS = {"video": "Vídeo", "audio": "Áudio", "imagem": "Imagem", "documento": "Documento",
         "outro": "Outros"}
POR_PAGINA = 200


def tipo_de(ext):
    ext = (ext or "").lower()
    if ext in EXT_AUDIO:
        return "audio"
    if ext in EXT_VIDEO_AUDIO:
        return "video"
    if ext in EXT_IMAGEM:
        return "imagem"
    if ext in EXT_DOCUMENTO:
        return "documento"
    return "outro"


def _tabela_busca():
    """Tabela para str.translate (rápida, em C): minúsculas sem acento e com
    _ - . ( ) etc. viram espaço — "mar aberto" acha "Mar_Aberto-FINAL.mov"."""
    import unicodedata
    t = {}
    for cp in range(0x250):
        ch = chr(cp)
        base = unicodedata.normalize("NFKD", ch)[:1].lower()
        if not base.isalnum() and ch != "/":
            base = " "
        if base != ch:
            t[cp] = base
    return t


_TABELA = _tabela_busca()


def normalizar(texto):
    return (texto or "").lower().translate(_TABELA)


_i = sys.intern     # formato, extensão, codec… se repetem milhares de vezes: guarda um só


class Arquivo:
    """Um arquivo do inventário, só com o que as telas usam (sem o bloco de mídia
    bruto). Com __slots__ e textos repetidos internados, o índice de TODOS os HDs
    cabe na memória de um computador comum (busca no acervo inteiro).
    Aceita a["campo"] e a.get("campo") como um dicionário."""
    __slots__ = ("caminho", "nome", "ext", "tipo", "bytes", "mtime", "sha256", "formato",
                 "puid", "duracao", "resolucao", "codec", "seq", "chave")

    def __getitem__(self, k):
        return getattr(self, k)

    def get(self, k, padrao=None):
        return getattr(self, k, padrao)

    @property
    def pasta(self):
        return self.caminho.rpartition("/")[0]


def _arquivo(d, seq):
    """O que a tela precisa de uma linha do manifesto."""
    caminho = str(d.get("caminho") or "").replace("\\", "/").strip("/")
    ext = _i((d.get("extensao") or "").lower())
    midia = resumo_midia(d)
    a = Arquivo()
    a.caminho = caminho
    a.nome = d.get("nome") or caminho.rpartition("/")[2]
    a.ext, a.tipo = ext, tipo_de(ext)
    a.bytes = int(d.get("tamanho_bytes") or 0)
    a.mtime = (d.get("mtime") or "")[:19]
    a.sha256 = d.get("sha256") or ""
    a.formato = _i(d.get("formato") or "")
    a.puid = _i(d.get("puid") or "")
    a.duracao = midia["duracao"]
    a.resolucao = _i(midia["resolucao"])
    a.codec = _i(midia["codec_video"] or midia["codec_audio"])
    a.seq = seq
    a.chave = normalizar(caminho)       # para a busca no acervo inteiro (sem refazer a cada busca)
    return a


class _Indice:
    def __init__(self):
        self.ident = None        # (dispositivo, inode) do arquivo lido
        self.pos = 0             # até onde o arquivo já foi lido (fim da última linha completa)
        self.cauda = b""         # últimos bytes lidos: conferem que o arquivo não foi trocado
        self.seq = 0             # nº de linhas aceitas (ordem de chegada)
        self.arquivos = {}       # caminho -> registro (o último vale: retomadas repetem)
        self.lock = threading.Lock()

    def atualizar(self, arq):
        st = arq.stat()
        ident = (st.st_dev, st.st_ino)
        with open(arq, "rb") as f:
            # Reescrito ("Completar dados" troca o arquivo inteiro)? Então refaz.
            # O inode nem sempre serve (exFAT/FAT no Windows): confere também se
            # os últimos bytes já lidos continuam lá.
            if self.pos:
                f.seek(self.pos - len(self.cauda))
                mudou = ident != self.ident or st.st_size < self.pos or f.read(len(self.cauda)) != self.cauda
                if mudou:
                    self.pos, self.seq, self.cauda, self.arquivos = 0, 0, b"", {}
            self.ident = ident
            if st.st_size == self.pos:
                return
            f.seek(self.pos)
            bloco = f.read()
        fim = bloco.rfind(b"\n") + 1          # só linhas completas: a última pode estar sendo escrita
        if not fim:
            return
        for linha in bloco[:fim].splitlines():
            if not linha.strip():
                continue
            try:
                d = json.loads(linha.decode("utf-8", errors="replace"))
            except Exception:
                continue
            self.seq += 1
            a = _arquivo(d, self.seq)
            if a["caminho"]:
                self.arquivos[a["caminho"]] = a
        self.pos += fim
        self.cauda = bloco[max(0, fim - 64):fim]

_INDICES = {}
_INDICES_LOCK = threading.Lock()


def _indice(manifest_dir, etiqueta):
    arq = nomes.manifesto(manifest_dir, etiqueta)
    if not arq.exists():
        return None
    with _INDICES_LOCK:
        ind = _INDICES.setdefault(str(arq), _Indice())
    with ind.lock:
        ind.atualizar(arq)
    return ind


def _limpar_pasta(pasta):
    partes = [p for p in str(pasta or "").replace("\\", "/").split("/") if p not in ("", ".", "..")]
    return "/".join(partes)


def _dentro(caminho, pasta):
    return not pasta or caminho.startswith(pasta + "/")


def _ordenar(itens, ordem):
    if ordem == "tamanho":
        return sorted(itens, key=lambda a: -a["bytes"])
    if ordem == "data":
        return sorted(itens, key=lambda a: a.get("mtime") or "", reverse=True)
    if ordem == "recentes":
        return sorted(itens, key=lambda a: -a.get("seq", 0))
    return sorted(itens, key=lambda a: a["nome"].lower())


def listar(manifest_dir, etiqueta, pasta="", busca="", tipo="", ordem="nome", pagina=1):
    """Uma "tela" do conteúdo: subpastas e arquivos de `pasta`, ou — com `busca`
    ou `tipo` — os arquivos que casam em toda a árvore abaixo de `pasta`.
    Devolve None se o HD não tem inventário aqui."""
    ind = _indice(manifest_dir, etiqueta)
    if ind is None:
        return None
    pasta = _limpar_pasta(pasta)
    busca = (busca or "").strip().lower()
    tipo = tipo if tipo in TIPOS else ""
    with ind.lock:
        todos = list(ind.arquivos.values())
        ultimo_seq = ind.seq

    prefixo = pasta + "/" if pasta else ""
    sub = {}
    diretos = []
    totais = {"arquivos": 0, "bytes": 0, "sem_hash": 0, "tipos": dict.fromkeys(TIPOS, 0)}
    filtrados = []
    for a in todos:
        if not _dentro(a["caminho"], pasta):
            continue
        totais["arquivos"] += 1
        totais["bytes"] += a["bytes"]
        totais["sem_hash"] += not a["sha256"]
        totais["tipos"][a["tipo"]] += 1
        if busca or tipo:
            if (not tipo or a.tipo == tipo) and (not busca or busca in a.caminho.lower()):
                filtrados.append(a)
            continue
        if a["pasta"] == pasta:
            diretos.append(a)
        else:
            filho = a["caminho"][len(prefixo):].split("/", 1)[0]
            s = sub.setdefault(filho, {"nome": filho, "caminho": prefixo + filho, "arquivos": 0,
                                       "bytes": 0, "tipos": dict.fromkeys(TIPOS, 0), "seq": 0})
            s["arquivos"] += 1
            s["bytes"] += a["bytes"]
            s["tipos"][a["tipo"]] += 1
            s["seq"] = max(s["seq"], a["seq"])

    lista = filtrados if (busca or tipo) else diretos
    lista = _ordenar(lista, ordem)
    paginas = max(1, -(-len(lista) // POR_PAGINA))
    pagina = min(max(1, int(pagina or 1)), paginas)
    chave = (lambda s: -s["bytes"]) if ordem == "tamanho" else (lambda s: s["nome"].lower())
    subpastas = sorted(sub.values(), key=chave)
    migalhas = []
    acumulado = ""
    for p in pasta.split("/") if pasta else []:
        acumulado = f"{acumulado}/{p}" if acumulado else p
        migalhas.append({"nome": p, "caminho": acumulado})
    pagina_arqs = lista[(pagina - 1) * POR_PAGINA: pagina * POR_PAGINA]
    try:
        mapa = mapa_copias(manifest_dir)
        copias = {a.caminho: c for a in pagina_arqs if (c := copias_de(mapa, etiqueta, a))}
    except Exception:
        copias = {}
    return {
        "etiqueta": etiqueta, "pasta": pasta, "migalhas": migalhas, "copias": copias,
        "busca": busca, "tipo": tipo, "ordem": ordem,
        "subpastas": [] if (busca or tipo) else subpastas,
        "arquivos": pagina_arqs,
        "encontrados": len(lista), "pagina": pagina, "paginas": paginas,
        "totais": totais, "total_hd": len(todos), "ultimo_seq": ultimo_seq,
    }



# ------------------------------------------------------- acervo inteiro (todos os HDs)

def _todos(manifest_dir):
    """[(etiqueta, índice)] de cada HD com inventário, atualizados (incremental)."""
    out = []
    for arq in sorted(Path(manifest_dir).glob("manifesto_*.jsonl")):
        etq = arq.name[len("manifesto_"):-len(".jsonl")]
        ind = _indice(manifest_dir, etq)
        if ind is not None:
            out.append((etq, ind))
    return out


_COPIAS = {"chave": None, "mapa": {}, "em": 0.0}
REFAZER_COPIAS_SEG = 60    # durante uma varredura o inventário cresce a cada segundo
_COPIAS_LOCK = threading.Lock()


def mapa_copias(manifest_dir):
    """SHA-256 -> [(etiqueta, caminho), ...] dos conteúdos que existem 2+ vezes no
    acervo (em qualquer HD). Refeito só quando algum inventário muda."""
    todos = _todos(manifest_dir)
    chave = tuple((e, id(i.arquivos), i.seq) for e, i in todos)
    with _COPIAS_LOCK:
        if _COPIAS["chave"] == chave:
            return _COPIAS["mapa"]
        # Só cresceu (varredura em curso, mesmos índices)? Refaz no máximo 1x/minuto.
        anterior = _COPIAS["chave"]
        if (anterior and [(e, i) for e, i, _s in anterior] == [(e, i) for e, i, _s in chave]
                and time.monotonic() - _COPIAS["em"] < REFAZER_COPIAS_SEG):
            return _COPIAS["mapa"]
        primeiro, mapa = {}, {}
        for etq, ind in todos:
            with ind.lock:
                arquivos = list(ind.arquivos.values())
            for a in arquivos:
                if not a.sha256:
                    continue
                p = primeiro.get(a.sha256)
                if p is None:
                    primeiro[a.sha256] = (etq, a.caminho)
                else:
                    mapa.setdefault(a.sha256, [p]).append((etq, a.caminho))
        _COPIAS["chave"], _COPIAS["mapa"], _COPIAS["em"] = chave, mapa, time.monotonic()
        return mapa


def copias_de(mapa, etiqueta, a):
    """Onde mais está o conteúdo de `a`: {"outros": [HDs], "aqui": nº de outras
    cópias no mesmo HD}. None se é a única cópia (ou não tem hash)."""
    lista = mapa.get(a.sha256) if a.sha256 else None
    if not lista:
        return None
    outros = sorted({e for e, _c in lista if e != etiqueta})
    aqui = sum(1 for e, c in lista if e == etiqueta and c != a.caminho)
    return {"outros": outros, "aqui": aqui}


BUSCA_POR_PAGINA = 100


def buscar(manifest_dir, busca="", tipo="", hd="", pagina=1, agrupar=True):
    """Busca por nome/pasta (ou começo do SHA-256) em TODOS os HDs inventariados.
    Primeiro os arquivos cujo NOME casa, depois os que casam só pela pasta.
    agrupar=True: cópias idênticas (mesmo SHA-256) viram UM resultado com todos
    os lugares onde estão — o acervo tem muitas cópias do mesmo bruto."""
    busca = " ".join((busca or "").split())
    termos = normalizar(busca).replace("/", " ").split()
    tipo = tipo if tipo in TIPOS else ""
    if not termos and not tipo:
        return None
    hexa = busca.lower()
    eh_hash = len(hexa) >= 8 and all(ch in "0123456789abcdef" for ch in hexa)
    achados, por_hd = [], {}
    total_acervo = 0
    for etq, ind in _todos(manifest_dir):
        with ind.lock:
            arquivos = list(ind.arquivos.values())
        total_acervo += len(arquivos)
        for a in arquivos:
            if tipo and a.tipo != tipo:
                continue
            if termos:
                if eh_hash and a.sha256.startswith(hexa):
                    rank = 0
                else:
                    cam = a.chave
                    if not all(t in cam for t in termos):
                        continue
                    nome = cam.rpartition("/")[2]
                    rank = 0 if all(t in nome for t in termos) else 1
            else:
                rank = 0
            por_hd[etq] = por_hd.get(etq, 0) + 1
            if hd and etq != hd:
                continue
            achados.append((rank, a.nome.lower(), etq, a))
    achados.sort(key=lambda x: x[:3])
    arquivos_achados = len(achados)
    bytes_achados = sum(x[3].bytes for x in achados)
    mapa = mapa_copias(manifest_dir)
    itens = []
    if agrupar:
        por_sha = {}
        for _r, _n, etq, a in achados:
            if a.sha256 and a.sha256 in por_sha:
                por_sha[a.sha256]["locais"].append({"hd": etq, "pasta": a.pasta})
                continue
            it = {"hd": etq, "a": a, "locais": [{"hd": etq, "pasta": a.pasta}]}
            if a.sha256:
                por_sha[a.sha256] = it
            itens.append(it)
        for it in itens:
            a = it["a"]
            todos = mapa.get(a.sha256) if a.sha256 else None
            achados_hds = {l["hd"] for l in it["locais"]}
            it["fora"] = sorted({e for e, _c in (todos or [])} - achados_hds)
            it["copias"] = None
    else:
        itens = [{"hd": etq, "a": a} for _r, _n, etq, a in achados]
    paginas = max(1, -(-len(itens) // BUSCA_POR_PAGINA))
    pagina = min(max(1, int(pagina or 1)), paginas)
    fatia = itens[(pagina - 1) * BUSCA_POR_PAGINA: pagina * BUSCA_POR_PAGINA]
    if not agrupar:
        for it in fatia:
            it["copias"] = copias_de(mapa, it["hd"], it["a"])
    return {
        "busca": busca, "tipo": tipo, "hd": hd if hd in por_hd else "", "agrupar": agrupar,
        "itens": fatia, "resultados": len(itens),
        "encontrados": arquivos_achados, "bytes": bytes_achados,
        "por_hd": sorted(por_hd.items(), key=lambda kv: -kv[1]),
        "pagina": pagina, "paginas": paginas, "total_acervo": total_acervo,
    }
