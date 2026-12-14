"""
Catálogo de obras: a camada que transforma "pastas em HDs" em ACERVO.

Uma OBRA (filme, registro, videoclipe…) tem uma ficha descritiva e uma ou mais
VERSÕES — cada versão aponta para uma pasta de um HD inventariado (master, cópia de
exibição, projeto de edição, material bruto…). Os números de cada versão (arquivos,
volume, duração, em quantos HDs existe) vêm do INVENTÁRIO, nunca do HD: o catálogo
funciona com os HDs desligados e se atualiza quando um HD é re-varrido.

Guardado em <manifestos>/catalogo.json (texto aberto, legível sem o programa), com
gravação atômica e uma cópia de segurança da versão anterior (catalogo.json.bak).
Exporta CSV com os campos mapeados para Dublin Core.
"""
import csv
import io
import json
import os
import re
import shutil
import threading
import uuid
import datetime
from pathlib import Path

import conteudo

ARQUIVO = "catalogo.json"

TIPOS_OBRA = {
    "curta": "Curta-metragem", "longa": "Longa-metragem", "documentario": "Documentário",
    "registro": "Registro (aula, evento, ensaio)", "videoclipe": "Videoclipe",
    "animacao": "Animação", "serie": "Série / episódio", "institucional": "Institucional",
    "entrevista": "Entrevista", "outro": "Outro",
}
TIPOS_VERSAO = {
    "master": "Master / cópia final", "exibicao": "Cópia de exibição", "edicao": "Projeto de edição",
    "bruto": "Material bruto", "som": "Som / trilha", "extras": "Extras / divulgação",
}
# Campos que contam para a "ficha completa" (o medidor do cartão).
FICHA = [("titulo", "Título"), ("ano", "Ano"), ("tipo", "Tipo"), ("direcao", "Direção"),
         ("sinopse", "Sinopse"), ("assuntos", "Assuntos"), ("origem", "Curso / projeto"),
         ("direitos", "Direitos / autorização")]
CAMPOS_TEXTO = ("titulo", "tipo", "direcao", "ficha_tecnica", "sinopse", "assuntos", "origem",
                "direitos", "observacoes")

_LOCK = threading.Lock()


def _agora():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _arquivo(manifest_dir):
    return Path(manifest_dir) / ARQUIVO


def carregar(manifest_dir):
    p = _arquivo(manifest_dir)
    if not p.exists():
        bak = p.with_suffix(".json.bak")          # gravação interrompida? volta à versão anterior
        if not bak.exists():
            return {"versao": 1, "obras": []}
        p = bak
    dados = json.loads(p.read_text(encoding="utf-8"))
    dados.setdefault("obras", [])
    return dados


def _salvar(manifest_dir, dados):
    """Grava num temporário e troca de uma vez (o catalogo.json nunca fica pela
    metade); a versão anterior fica em catalogo.json.bak."""
    p = _arquivo(manifest_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    if p.exists():
        try:
            shutil.copy2(p, p.with_suffix(".json.bak"))
        except OSError:
            pass
    os.replace(tmp, p)


def obter(manifest_dir, oid):
    return next((o for o in carregar(manifest_dir)["obras"] if o.get("id") == oid), None)


def _limpar_pasta(pasta):
    return conteudo._limpar_pasta(pasta)


def _ano(v):
    v = str(v or "").strip()
    if not v:
        return None
    if not re.fullmatch(r"(19|20)\d\d", v):
        raise ValueError("Ano deve ter 4 dígitos (ex.: 2019).")
    return int(v)


def gravar(manifest_dir, campos, versoes, oid=None):
    """Cria (oid=None) ou atualiza uma obra. `versoes`: [{tipo, disco, pasta}].
    Devolve a obra gravada. ValueError com mensagem legível se algo não confere."""
    titulo = (campos.get("titulo") or "").strip()
    if not titulo:
        raise ValueError("Dê um título à obra.")
    obra = {k: (campos.get(k) or "").strip() for k in CAMPOS_TEXTO}
    obra["titulo"] = titulo
    obra["ano"] = _ano(campos.get("ano"))
    if obra["tipo"] not in TIPOS_OBRA:
        obra["tipo"] = ""
    vs, vistos = [], set()
    for v in versoes or []:
        disco = (v.get("disco") or "").strip()
        pasta = _limpar_pasta(v.get("pasta"))
        if not disco:
            continue
        if (disco, pasta) in vistos:
            continue
        vistos.add((disco, pasta))
        vs.append({"tipo": v.get("tipo") if v.get("tipo") in TIPOS_VERSAO else "master",
                   "disco": disco, "pasta": pasta})
    obra["versoes"] = vs
    with _LOCK:
        dados = carregar(manifest_dir)
        antiga = next((o for o in dados["obras"] if o.get("id") == oid), None) if oid else None
        if oid and antiga is None:
            raise ValueError("Obra não encontrada (foi excluída?).")
        obra["id"] = oid or uuid.uuid4().hex[:12]
        obra["criado_em"] = antiga.get("criado_em") if antiga else _agora()
        obra["atualizado_em"] = _agora()
        if antiga:
            dados["obras"] = [obra if o is antiga else o for o in dados["obras"]]
        else:
            dados["obras"].append(obra)
        _salvar(manifest_dir, dados)
    return obra


def excluir(manifest_dir, oid):
    with _LOCK:
        dados = carregar(manifest_dir)
        antes = len(dados["obras"])
        dados["obras"] = [o for o in dados["obras"] if o.get("id") != oid]
        if len(dados["obras"]) != antes:
            _salvar(manifest_dir, dados)
            return True
    return False


# ------------------------------------------------------------------ sugestões

_PALAVRAS_VERSAO = [
    ("bruto", ("bruto", "brutos", "raw", "camera", "câmera", "cam", "clip", "m4root", "private", "dcim")),
    ("edicao", ("projeto", "premiere", "edicao", "edição", "montagem", "timeline", "davinci", "prproj",
                "after effects", "fcpx", "resolve")),
    ("som", ("audio", "áudio", "som", "trilha", "mix", "wav")),
    ("exibicao", ("exibicao", "exibição", "web", "youtube", "instagram", "dcp", "h264", "export", "exports")),
    ("extras", ("extras", "making", "divulgacao", "divulgação", "still", "stills", "fotos", "cartaz")),
    ("master", ("master", "final", "finalizado", "entrega")),
]


# Pastas que NÃO são o título da obra. ESTRUTURA: o que a câmera/cartão/programa
# cria sozinho (M4ROOT/CLIP, CAM 3/AA0001, PRIVATE, autosalvamentos) — nem a versão
# deve apontar para ali. ETAPA: como a equipe organiza a obra (01_BRUTO,
# 03_PROJETO, AFTER EFFECTS) — é a versão, mas o título está acima.
_ESTRUTURA = re.compile(
    r"^(clip|clips|m4root|private|dcim|avchd|bdmv|stream|xdroot|thmbnl|sub|general|contents|"
    r"cam|camera|camara|câmera|fx\d*|a7s\w*|cartao|cartão|card|aa\d+|[a-z]?\d+|"
    r".*auto-?save.*|salvamento automático.*|media cache.*)$")
_ETAPA = re.compile(
    r"^(bruto|brutos|raw|projeto|projetos|premiere|after effects|davinci|resolve|fcpx|final cut|"
    r"edicao|edição|montagem|audio|áudio|som|sons|trilha|export|exports|render|renders|final|finais|"
    r"master|extras|stills|fotos|midias|mídias|video|vídeo|videos|vídeos|dcp|arquivos extras)$")


def _base_nome(nome):
    n = re.sub(r"^[\d_\-. ]+(?=\D)", "", nome.strip()).lower()      # 01_BRUTO -> bruto
    return re.sub(r"[\s_-]+\d+$", "", n)                           # "CAM 3", "FX30 2" -> cam, fx30


def _estrutura(nome):
    return bool(_ESTRUTURA.match(_base_nome(nome)))


def _generica(nome):
    b = _base_nome(nome)
    return bool(_ESTRUTURA.match(b) or _ETAPA.match(b))


def _titulo(nome):
    t = "".join(ch for ch in nome if not 0xE000 <= ord(ch) <= 0xF8FF)   # caracteres privados (":" do Mac)
    t = re.sub(r"\.(Lab\w*|CTD|CB\w*)$", "", t, flags=re.I)              # sufixos de laboratório da escola
    t = re.sub(r"[\s_-]*\d{6,8}$", "", t)                                # data colada no fim (130225)
    t = re.sub(r"_+", " ", t)
    t = re.sub(r"^\d+[\s.-]+(?=\D)", "", t)                              # "01 - Nome" -> "Nome"
    return " ".join(t.split()) or nome


def sugerir(disco, pasta):
    """Ficha inicial a partir do caminho: título = nome da pasta mais próxima que
    não seja estrutura de câmera/etapa; ano = o último 19xx/20xx do caminho;
    tipo de versão = pela primeira pasta "de etapa" encontrada (bruto, projeto…)."""
    pasta = _limpar_pasta(pasta)
    partes = pasta.split("/") if pasta else []
    fim = len(partes)                          # a versão sobe só acima da estrutura de câmera
    while fim > 1 and _estrutura(partes[fim - 1]):
        fim -= 1
    i = fim - 1                                # o título sobe também acima das etapas
    while i > 0 and _generica(partes[i]):
        i -= 1
    titulo = _titulo(partes[i]) if partes else disco
    anos = re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", pasta)
    tipo_v = "master"
    baixo = pasta.lower()
    for t, palavras in _PALAVRAS_VERSAO:
        if any(re.search(r"(^|[/_\-. ])" + re.escape(p) + r"($|[/_\-. ])", baixo) for p in palavras):
            tipo_v = t
            break
    # Catalogar ".../Filme/01_BRUTO/CAM/M4ROOT/CLIP" liga a versão "bruto" a ".../Filme/01_BRUTO".
    return {"titulo": titulo, "ano": anos[-1] if anos else "",
            "versoes": [{"tipo": tipo_v, "disco": disco, "pasta": "/".join(partes[:fim])}]}


def obras_da_pasta(manifest_dir, disco, pasta):
    """Obras com uma versão nesta pasta (ou numa pasta acima dela).
    Devolve [(obra, tipo_da_versão, exata)]."""
    pasta = _limpar_pasta(pasta)
    out = []
    for o in carregar(manifest_dir)["obras"]:
        for v in o.get("versoes", []):
            if v.get("disco") != disco:
                continue
            vp = v.get("pasta") or ""
            if pasta == vp or (not vp) or pasta.startswith(vp + "/"):
                out.append((o, v.get("tipo"), pasta == vp))
                break
    return out


# ------------------------------------------------------------------ métricas

def _seg(hhmmss):
    try:
        h, m, s = (int(x) for x in str(hhmmss).split(":"))
        return h * 3600 + m * 60 + s
    except Exception:
        return 0


def duracao_legivel(seg):
    if not seg:
        return ""
    h, m = seg // 3600, (seg % 3600) // 60
    return f"{h}h{m:02d}" if h else f"{m} min" if m else f"{seg} s"


def _metricas_vazias(inventario):
    return {"inventario": inventario, "arquivos": 0, "bytes": 0, "segundos": 0,
            "bytes_protegidos": 0, "outros_hds": set(), "tipos": dict.fromkeys(conteudo.TIPOS, 0)}


def metricas(manifest_dir, versoes, mapa=None):
    """{(disco, pasta): métricas} de várias versões de uma vez — UMA passada por HD,
    não uma por versão. Métricas: arquivos, volume, duração dos vídeos e PROTEÇÃO
    (quanto do volume existe também em outro HD), tudo a partir do inventário."""
    if mapa is None:
        mapa = conteudo.mapa_copias(manifest_dir)
    por_disco = {}
    for v in versoes:
        por_disco.setdefault(v.get("disco"), set()).add(v.get("pasta") or "")
    out = {}
    for disco, pastas in por_disco.items():
        ind = conteudo._indice(manifest_dir, disco)
        for p in pastas:
            out[(disco, p)] = _metricas_vazias(ind is not None)
        if ind is None:
            continue
        with ind.lock:
            arquivos = list(ind.arquivos.values())
        for a in arquivos:
            alvos = []
            if "" in pastas:
                alvos.append("")
            pos = a.caminho.find("/")
            while pos != -1:
                pre = a.caminho[:pos]
                if pre in pastas:
                    alvos.append(pre)
                pos = a.caminho.find("/", pos + 1)
            if not alvos:
                continue
            c = conteudo.copias_de(mapa, disco, a)
            for p in alvos:
                m = out[(disco, p)]
                m["arquivos"] += 1
                m["bytes"] += a.bytes
                m["tipos"][a.tipo] += 1
                if a.tipo == "video" and a.duracao:
                    m["segundos"] += _seg(a.duracao)
                if c and c["outros"]:
                    m["bytes_protegidos"] += a.bytes
                    m["outros_hds"].update(c["outros"])
    return out


def completude(obra):
    feitos = [rot for k, rot in FICHA if obra.get(k)]
    faltam = [rot for k, rot in FICHA if not obra.get(k)]
    return {"feitos": len(feitos), "total": len(FICHA), "faltam": faltam,
            "pct": round(100 * len(feitos) / len(FICHA))}


def resumo_obra(manifest_dir, obra, mapa=None, ms=None):
    """A obra com os números do inventário, para cartão e página de detalhe."""
    if ms is None:
        ms = metricas(manifest_dir, obra.get("versoes", []), mapa)
    versoes, hds, total, prot, seg = [], set(), 0, 0, 0
    sem_inventario = []
    for v in obra.get("versoes", []):
        m = ms.get((v.get("disco"), v.get("pasta") or "")) or _metricas_vazias(False)
        versoes.append(dict(v, m=m, rotulo=TIPOS_VERSAO.get(v.get("tipo"), v.get("tipo")),
                            protegido_pct=round(100 * m["bytes_protegidos"] / m["bytes"]) if m["bytes"] else 0))
        hds.add(v.get("disco"))
        hds.update(m["outros_hds"])
        if not m["inventario"]:
            sem_inventario.append(v.get("disco"))
        total += m["bytes"]
        prot += m["bytes_protegidos"]
        if v.get("tipo") in ("master", "exibicao"):
            seg = max(seg, m["segundos"])
    # "Segura" = todo o volume da obra existe também em outro HD.
    pct = round(100 * prot / total) if total else 0
    if not total:
        situacao = "sem_dados"
    elif prot >= total * 0.99:
        situacao = "segura"
    elif prot:
        situacao = "parcial"
    else:
        situacao = "risco"
    return dict(obra, versoes_m=versoes, hds=sorted(hds), bytes=total, protegido_pct=pct,
                situacao=situacao, duracao=duracao_legivel(seg), ficha=completude(obra),
                sem_inventario=sem_inventario, tipo_rotulo=TIPOS_OBRA.get(obra.get("tipo"), ""))


SITUACOES = {"segura": "Em 2+ HDs", "parcial": "Parte só em 1 HD", "risco": "Só em 1 HD",
             "sem_dados": "Pasta não encontrada"}


def listar(manifest_dir, busca="", tipo="", ano="", situacao="", incompletas=False):
    dados = carregar(manifest_dir)
    termos = conteudo.normalizar(busca).replace("/", " ").split()
    todas, por_ano, por_situacao = [], {}, dict.fromkeys(SITUACOES, 0)
    if dados["obras"]:
        mapa = conteudo.mapa_copias(manifest_dir)
        ms = metricas(manifest_dir, [v for o in dados["obras"] for v in o.get("versoes", [])], mapa)
        todas = [resumo_obra(manifest_dir, o, mapa, ms) for o in dados["obras"]]
    for r in todas:
        if r.get("ano"):
            por_ano[r["ano"]] = por_ano.get(r["ano"], 0) + 1
        por_situacao[r["situacao"]] += 1
    out = []
    for r in todas:
        if termos:
            alvo = conteudo.normalizar(" ".join(str(r.get(k) or "") for k in
                                                ("titulo", "direcao", "assuntos", "origem", "sinopse", "ficha_tecnica")))
            if not all(t in alvo for t in termos):
                continue
        if tipo and r.get("tipo") != tipo:
            continue
        if ano and str(r.get("ano") or "") != str(ano):
            continue
        if situacao and r["situacao"] != situacao:
            continue
        if incompletas and r["ficha"]["pct"] == 100:
            continue
        out.append(r)
    out.sort(key=lambda r: (-(r.get("ano") or 0), r["titulo"].lower()))
    return {"obras": out, "total": len(todas), "por_ano": sorted(por_ano.items()),
            "por_situacao": por_situacao,
            "completas": sum(1 for r in todas if r["ficha"]["pct"] == 100),
            "bytes": sum(r["bytes"] for r in todas)}


# ------------------------------------------------------------------ exportação

# Campos do catálogo -> Dublin Core (padrão aberto, aceito por repositórios).
DUBLIN_CORE = [("dc:identifier", "id"), ("dc:title", "titulo"), ("dc:date", "ano"),
               ("dc:type", "tipo"), ("dc:creator", "direcao"), ("dc:contributor", "ficha_tecnica"),
               ("dc:description", "sinopse"), ("dc:subject", "assuntos"), ("dc:source", "origem"),
               ("dc:rights", "direitos")]


def exportar_csv(manifest_dir):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([dc for dc, _k in DUBLIN_CORE] + ["versoes (tipo:HD:pasta)", "observacoes", "atualizado_em"])
    for o in carregar(manifest_dir)["obras"]:
        linha = []
        for _dc, k in DUBLIN_CORE:
            val = o.get(k)
            if k == "tipo":
                val = TIPOS_OBRA.get(val, val)
            linha.append("" if val is None else val)
        versoes = " | ".join(f"{TIPOS_VERSAO.get(v.get('tipo'), v.get('tipo'))}:{v.get('disco')}:{v.get('pasta')}"
                             for v in o.get("versoes", []))
        w.writerow(linha + [versoes, o.get("observacoes", ""), o.get("atualizado_em", "")])
    return "﻿" + buf.getvalue()          # BOM: o Excel abre com acentos certos
