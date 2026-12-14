#!/usr/bin/env python3
"""
PRESERVA-SCAN — planejador de deduplicação (fase 2).

Lê os manifestos das varreduras e, agrupando por CONTEÚDO (SHA-256), propõe um
plano para liberar espaço mantendo a segurança de preservação. NÃO apaga nada:
produz apenas um plano em CSV/JSON que a equipe revisa e executa manualmente.

Política (padrão, escolhida no projeto):
  - manter ao menos DUAS cópias de cada conteúdo, em DOIS discos diferentes;
  - só é "removível" o que exceder isso (3ª cópia em diante, ou cópia extra no
    mesmo disco);
  - a cópia que FICA ("principal") é a de caminho mais organizado — penaliza
    pastas soltas (Downloads, Área de Trabalho, temp, "nova pasta", cópia…),
    caminhos muito profundos e nomes de arquivo com marca de duplicata.

Conteúdo que hoje só existe em UM disco não tem redundância de 2 discos: o plano
mantém 1 cópia, marca as cópias extras (no mesmo disco) como removíveis e SINALIZA
o conteúdo como "risco: 1 disco" — candidato à etapa de espelhamento.

Uso:
    python dedup.py --manifestos ./manifestos --saida ./dedup
    python dedup.py --manifestos ./manifestos --saida ./dedup --copias 2 --discos 2
"""
import os
import csv
import json
import datetime
import argparse
from pathlib import Path

try:
    from relatorio import _manifestos, _linhas, humano  # reaproveita utilitários
except Exception:  # execução fora da pasta scanner/
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from relatorio import _manifestos, _linhas, humano

# Marcas de "lugar solto / não-oficial" no caminho — cópia ali é pior candidata a ficar.
_LIXO_CAMINHO = (
    "download", "downloads", "área de trabalho", "area de trabalho", "desktop",
    "temp", "tmp", "temporario", "temporário", "cache", "lixeira", "recycle",
    "$recycle", "nova pasta", "new folder", "sem título", "sem titulo",
    "untitled", "conflicted", "conflito", "backup", "bkp", "old", "antigo",
    "antigos", "novo", "nova", "copia", "cópia", "copy", "duplicad",
)
# Marcas no NOME do arquivo que indicam duplicata ("- Cópia", "(1)", "copy 2"…).
_LIXO_NOME = ("- cópia", "- copia", "- copy", "copy", "cópia", "copia",
              "(1)", "(2)", "(3)", "(cópia", "(copia", "_copy", "_copia", "_cópia")


def _chave_manter(copia):
    """Ordena cópias do MESMO conteúdo: menor tupla = melhor candidata a FICAR.
    Critérios, em ordem: menos marcas de 'lugar solto' no caminho, menos marcas de
    duplicata no nome, caminho mais raso, caminho mais curto e, por fim, ordem
    alfabética (determinística/auditável)."""
    caminho = (copia.get("caminho") or "")
    cl = caminho.lower()
    nome = (copia.get("nome") or "").lower()
    lixo_cam = sum(1 for t in _LIXO_CAMINHO if t in cl)
    lixo_nome = sum(1 for t in _LIXO_NOME if t in nome)
    profundidade = cl.replace("\\", "/").count("/")
    return (lixo_cam, lixo_nome, profundidade, len(caminho),
            copia.get("disco_label") or "", caminho)


def _planejar_grupo(copias, min_copias, min_discos):
    """Dada a lista de cópias de UM conteúdo, decide quais FICAM e quais podem SAIR.
    Devolve (mantidos, removiveis, n_discos, risco_um_disco)."""
    discos = {}
    for c in copias:
        discos.setdefault(c.get("disco_label") or "?", []).append(c)
    for lst in discos.values():
        lst.sort(key=_chave_manter)

    # Ordena os discos pela qualidade da MELHOR cópia de cada um.
    discos_ord = sorted(discos.items(), key=lambda kv: _chave_manter(kv[1][0]))
    n_discos = len(discos_ord)

    mantidos = []
    if n_discos >= min_discos:
        # Mantém a melhor cópia de cada um dos `min_discos` melhores discos.
        for _disco, lst in discos_ord[:min_discos]:
            mantidos.append(lst[0])
        risco = False
    else:
        # Só existe em 1 disco (ou menos que o mínimo): mantém 1 cópia; sem
        # redundância entre discos — sinaliza para a etapa de espelhamento.
        mantidos.append(discos_ord[0][1][0])
        risco = True

    ids_mantidos = {id(c) for c in mantidos}
    removiveis = [c for c in copias if id(c) not in ids_mantidos]
    return mantidos, removiveis, n_discos, risco


def _disco_vazio():
    return {"arquivos": 0, "bytes": 0, "removiveis": 0, "bytes_removiveis": 0, "risco_bytes": 0}


# Motivos do plano em poucas palavras (filtro da tela).
MOTIVOS = {
    "mesmo_disco": "cópia extra no mesmo HD",
    "excedente": "cópia além de 2 em 2 HDs",
    "risco": "cópia extra num conteúdo que só está em 1 HD",
}


def _motivo_curto(motivo):
    m = (motivo or "").lower()
    if "só 1 disco" in m:
        return "risco"
    if "mesmo disco" in m:
        return "mesmo_disco"
    return "excedente"


def _assinatura(manifest_dir):
    """Tamanho + data de cada manifesto: se mudar, o plano ficou desatualizado."""
    out = {}
    for mf in _manifestos(manifest_dir):
        st = mf.stat()
        out[mf.name] = [st.st_size, int(st.st_mtime)]
    return out


def desatualizado(manifest_dir, resumo):
    """Lista do que mudou desde que o plano foi gerado (vazia = plano em dia)."""
    antes = (resumo or {}).get("manifestos")
    if antes is None:
        return []
    agora = _assinatura(manifest_dir)
    mudou = [n for n, v in agora.items() if antes.get(n) != v]
    sumiu = [n for n in antes if n not in agora]
    return sorted(mudou + sumiu)


def ler_resumo(saida_dir):
    p = Path(saida_dir) / "plano_dedup_resumo.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _pasta_de(caminho):
    return str(caminho or "").replace("\\", "/").strip("/").rpartition("/")[0]


def ler_plano(saida_dir, disco="", motivo="", busca="", pagina=1, por_pagina=25):
    """O plano agrupado para a TELA: um grupo por conteúdo (SHA-256), com a(s)
    cópia(s) que FICAM e as que podem SAIR, do que libera mais espaço para o que
    libera menos. Filtros: HD (onde sai), motivo e trecho do caminho/nome."""
    saida = Path(saida_dir)
    plano, manter = saida / "plano_dedup.csv", saida / "plano_dedup_manter.csv"
    if not plano.exists():
        return None
    busca = (busca or "").strip().lower()
    grupos = {}
    with open(plano, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            g = grupos.get(r["sha256"])
            if g is None:
                g = grupos[r["sha256"]] = {"sha256": r["sha256"], "sai": [], "fica": [],
                                           "tamanho": int(r.get("tamanho_bytes") or 0),
                                           "risco": False}
            mc = _motivo_curto(r.get("motivo"))
            g["risco"] = g["risco"] or mc == "risco"
            g["sai"].append({"disco": r["disco_label"], "caminho": r["caminho"],
                             "pasta": _pasta_de(r["caminho"]), "motivo": r.get("motivo") or "",
                             "motivo_curto": mc})
    if manter.exists():
        with open(manter, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                g = grupos.get(r["sha256"])
                if g is not None:
                    g["fica"].append({"disco": r["disco_label"], "caminho": r["caminho"],
                                      "pasta": _pasta_de(r["caminho"])})
    lista = []
    discos = set()
    for g in grupos.values():
        for c in g["sai"]:
            discos.add(c["disco"])
        if disco and not any(c["disco"] == disco for c in g["sai"]):
            continue
        if motivo and not any(c["motivo_curto"] == motivo for c in g["sai"]):
            continue
        if busca and not any(busca in c["caminho"].lower() for c in g["sai"] + g["fica"]):
            continue
        g["libera"] = g["tamanho"] * len(g["sai"])
        g["nome"] = (g["fica"] or g["sai"])[0]["caminho"].replace("\\", "/").rsplit("/", 1)[-1]
        lista.append(g)
    lista.sort(key=lambda g: (-g["libera"], g["nome"].lower()))
    paginas = max(1, -(-len(lista) // por_pagina))
    pagina = min(max(1, int(pagina or 1)), paginas)
    return {
        "grupos": lista[(pagina - 1) * por_pagina: pagina * por_pagina],
        "encontrados": len(lista), "bytes_filtrados": sum(g["libera"] for g in lista),
        "pagina": pagina, "paginas": paginas, "discos": sorted(discos),
        "disco": disco, "motivo": motivo if motivo in MOTIVOS else "", "busca": busca,
    }


def planejar(manifest_dir, saida_dir, min_copias=2, min_discos=2):
    manifest_dir, saida = Path(manifest_dir), Path(saida_dir)
    saida.mkdir(parents=True, exist_ok=True)

    # Agrupa cópias por SHA-256 (memória ~ nº de arquivos com hash).
    por_sha = {}
    total_arq = 0
    por_disco = {}       # disco -> agregados para a tela ("antes" e "depois" por HD)
    for mf in _manifestos(manifest_dir):
        for r in _linhas(mf):
            disco = r.get("disco_label") or mf.stem.replace("manifesto_", "")
            pd = por_disco.setdefault(disco, _disco_vazio())
            pd["arquivos"] += 1
            pd["bytes"] += int(r.get("tamanho_bytes") or 0)
            sha = r.get("sha256")
            if not sha:
                continue
            total_arq += 1
            por_sha.setdefault(sha, []).append({
                "sha256": sha,
                "disco_label": r.get("disco_label"),
                "caminho": r.get("caminho"),
                "nome": r.get("nome"),
                "tamanho_bytes": int(r.get("tamanho_bytes") or 0),
            })

    plano_csv = saida / "plano_dedup.csv"
    manter_csv = saida / "plano_dedup_manter.csv"
    grupos = removiveis_tot = bytes_recuperaveis = 0
    grupos_risco = arq_risco = bytes_risco = 0
    por_motivo = {}

    with open(plano_csv, "w", newline="", encoding="utf-8") as fp, \
         open(manter_csv, "w", newline="", encoding="utf-8") as fm:
        wp = csv.writer(fp)
        wp.writerow(["sha256", "disco_label", "caminho", "tamanho_bytes", "motivo",
                     "manter_disco", "manter_caminho"])
        wm = csv.writer(fm)
        wm.writerow(["sha256", "disco_label", "caminho", "tamanho_bytes",
                     "copias_no_acervo", "discos", "risco_1_disco"])

        for sha, copias in por_sha.items():
            if len(copias) < 2:
                continue  # conteúdo único: nada a deduplicar
            grupos += 1
            mantidos, removiveis, n_discos, risco = _planejar_grupo(
                copias, min_copias, min_discos)
            principal = mantidos[0]
            for c in mantidos:
                wm.writerow([sha, c["disco_label"], c["caminho"], c["tamanho_bytes"],
                             len(copias), n_discos, "sim" if risco else "não"])
            if risco:
                grupos_risco += 1
                arq_risco += len(mantidos)
                bytes_risco += sum(c["tamanho_bytes"] for c in mantidos)
                for c in mantidos:
                    pd = por_disco.setdefault(c["disco_label"] or "?", _disco_vazio())
                    pd["risco_bytes"] += c["tamanho_bytes"]
            for c in removiveis:
                mesmo_disco = c["disco_label"] == principal["disco_label"]
                if risco:
                    motivo = "cópia extra no mesmo disco (só 1 disco — espelhar depois)"
                elif mesmo_disco:
                    motivo = "cópia extra no mesmo disco"
                else:
                    motivo = f"cópia além das {min_copias} em {min_discos} discos"
                wp.writerow([sha, c["disco_label"], c["caminho"], c["tamanho_bytes"],
                             motivo, principal["disco_label"], principal["caminho"]])
                pd = por_disco.setdefault(c["disco_label"] or "?", _disco_vazio())
                pd["removiveis"] += 1
                pd["bytes_removiveis"] += c["tamanho_bytes"]
                pm = por_motivo.setdefault(_motivo_curto(motivo), [0, 0])
                pm[0] += 1
                pm[1] += c["tamanho_bytes"]
                removiveis_tot += 1
                bytes_recuperaveis += c["tamanho_bytes"]

    for d, pd in por_disco.items():
        pd["bytes_depois"] = pd["bytes"] - pd["bytes_removiveis"]
        pd["humano"] = humano(pd["bytes"])
        pd["removiveis_humano"] = humano(pd["bytes_removiveis"])
        pd["depois_humano"] = humano(pd["bytes_depois"])
    resumo = {
        "gerado_em": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "manifestos": _assinatura(manifest_dir),
        "politica": {"min_copias": min_copias, "min_discos": min_discos,
                     "principal": "caminho mais organizado"},
        "arquivos_no_acervo": total_arq,
        "conteudos_unicos": len(por_sha),
        "grupos_com_duplicata": grupos,
        "arquivos_removiveis": removiveis_tot,
        "bytes_recuperaveis": bytes_recuperaveis,
        "espaco_recuperavel_humano": humano(bytes_recuperaveis),
        "bytes_no_acervo": sum(pd["bytes"] for pd in por_disco.values()),
        "por_disco": dict(sorted(por_disco.items(), key=lambda kv: -kv[1]["bytes_removiveis"])),
        "por_motivo": {m: {"arquivos": v[0], "bytes": v[1], "humano": humano(v[1])}
                       for m, v in sorted(por_motivo.items(), key=lambda kv: -kv[1][1])},
        "risco_1_disco": {
            "grupos": grupos_risco,
            "arquivos_sem_redundancia_entre_discos": arq_risco,
            "bytes": bytes_risco,
            "volume_humano": humano(bytes_risco),
            "observacao": ("conteúdos que hoje só existem em 1 disco — mantidos, "
                           "mas precisam ser espelhados num 2º disco para ficarem seguros"),
        },
    }
    (saida / "plano_dedup_resumo.json").write_text(
        json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Plano de deduplicação gerado em: {saida}")
    print(f"  Grupos com duplicata: {grupos}")
    print(f"  Arquivos removíveis:  {removiveis_tot}")
    print(f"  Espaço recuperável:   {humano(bytes_recuperaveis)}")
    if grupos_risco:
        print(f"  ATENÇÃO — {grupos_risco} conteúdo(s) só em 1 disco "
              f"({humano(bytes_risco)}): manter e espelhar.")
    return resumo


def main():
    ap = argparse.ArgumentParser(description="Planejador de deduplicação do PRESERVA-SCAN")
    ap.add_argument("--manifestos", default="./manifestos")
    ap.add_argument("--saida", default="./dedup")
    ap.add_argument("--copias", type=int, default=2, help="cópias a manter (padrão 2)")
    ap.add_argument("--discos", type=int, default=2, help="discos distintos a manter (padrão 2)")
    a = ap.parse_args()
    planejar(a.manifestos, a.saida, min_copias=a.copias, min_discos=a.discos)


if __name__ == "__main__":
    main()
