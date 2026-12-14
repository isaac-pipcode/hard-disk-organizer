#!/usr/bin/env python3
"""Busca no acervo inteiro (todos os HDs) e "também em": onde mais está cada arquivo."""
import json
import sys
import tempfile
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_RAIZ / "scanner"))
import conteudo  # noqa: E402

A, B, C = "a" * 64, "b" * 64, "c" * 64


def _hd(p, etq, linhas):
    with open(p / f"manifesto_{etq}.jsonl", "w", encoding="utf-8") as f:
        for cam, sha, tam in linhas:
            nome = cam.rsplit("/", 1)[-1]
            f.write(json.dumps({"disco_label": etq, "caminho": cam, "nome": nome,
                                "extensao": nome.rsplit(".", 1)[-1], "tamanho_bytes": tam,
                                "sha256": sha}) + "\n")


def verificar():
    falhas = []

    def ck(nome, got, exp):
        print(f"  [{'OK ' if got == exp else 'FALHA'}] {nome}: {got!r}")
        if got != exp:
            falhas.append(nome)

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        _hd(p, "HD A", [("Obras/Mar Aberto/mar_aberto_final.mov", A, 100),
                        ("Obras/Mar Aberto/bruto/cena1.mov", B, 50),
                        ("Downloads/mar_aberto_final (1).mov", A, 100)])
        _hd(p, "HD B", [("2019/MAR ABERTO/master.mov", A, 100),
                        ("2019/outro/foto.jpg", C, 5)])

        g = conteudo.buscar(p, "mar aberto")
        ck("agrupado: 3 cópias do mesmo conteúdo viram 1 resultado", (g["encontrados"], g["resultados"]), (4, 2))
        ck("agrupado: todos os lugares", sorted(l["hd"] for l in g["itens"][0]["locais"]), ["HD A", "HD A", "HD B"])
        r = conteudo.buscar(p, "mar aberto", agrupar=False)
        ck("acha nos dois HDs", r["encontrados"], 4)
        ck("nome casa antes da pasta", [i["a"].nome for i in r["itens"]][:2],
           ["mar_aberto_final (1).mov", "mar_aberto_final.mov"])
        ck("contagem por HD", dict(r["por_hd"]), {"HD A": 3, "HD B": 1})
        ck("filtro por HD", conteudo.buscar(p, "mar aberto", hd="HD B")["encontrados"], 1)
        ck("filtro por tipo", conteudo.buscar(p, "", tipo="imagem")["encontrados"], 1)
        ck("busca pelo começo do hash", [i["hd"] for i in conteudo.buscar(p, "cccccccc", agrupar=False)["itens"]], ["HD B"])
        ck("busca vazia não lista o acervo", conteudo.buscar(p, "  "), None)

        final = next(i for i in r["itens"] if i["a"].nome == "mar_aberto_final.mov")
        ck("também em: outro HD + 1 cópia no mesmo HD", final["copias"], {"outros": ["HD B"], "aqui": 1})
        bruto = next(i for i in r["itens"] if i["a"].nome == "cena1.mov")
        ck("cópia única: nada", bruto["copias"], None)

        lst = conteudo.listar(p, "HD B", pasta="2019/MAR ABERTO")
        ck("listagem do HD mostra onde mais está", lst["copias"]["2019/MAR ABERTO/master.mov"],
           {"outros": ["HD A"], "aqui": 0})
    print("RESULTADO:", "OK" if not falhas else f"FALHOU — {falhas}")
    return not falhas


if __name__ == "__main__":
    sys.exit(0 if verificar() else 1)
