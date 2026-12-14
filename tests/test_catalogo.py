#!/usr/bin/env python3
"""Catálogo de obras: ficha, versões ligadas a pastas dos HDs, números vindos do
inventário (volume, duração, proteção em 2+ HDs), filtros e exportação Dublin Core."""
import json
import sys
import tempfile
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_RAIZ / "scanner"))
import catalogo  # noqa: E402

MI = {"media": {"track": [{"@type": "General", "Duration": "600"}, {"@type": "Video", "Format": "ProRes"}]}}


def _hd(p, etq, linhas):
    with open(p / f"manifesto_{etq}.jsonl", "w", encoding="utf-8") as f:
        for cam, sha, tam, mi in linhas:
            nome = cam.rsplit("/", 1)[-1]
            f.write(json.dumps({"disco_label": etq, "caminho": cam, "nome": nome,
                                "extensao": nome.rsplit(".", 1)[-1], "tamanho_bytes": tam,
                                "sha256": sha, "mediainfo": mi}) + "\n")


def verificar():
    falhas = []

    def ck(nome, got, exp):
        print(f"  [{'OK ' if got == exp else 'FALHA'}] {nome}: {got!r}")
        if got != exp:
            falhas.append(nome)

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        _hd(p, "HD A", [("2019/Mar Aberto/final/mar_aberto.mov", "a" * 64, 1000, MI),
                        ("2019/Mar Aberto/01_BRUTO/cena1.mov", "b" * 64, 4000, MI),
                        ("2021/Outro/x.mov", "c" * 64, 10, None)])
        _hd(p, "HD B", [("Backup/mar_aberto.mov", "a" * 64, 1000, MI)])

        s = catalogo.sugerir("HD A", "2019/Mar Aberto/01_BRUTO")
        ck("sugestão: título sobe acima da pasta genérica", s["titulo"], "Mar Aberto")
        ck("sugestão: ano do caminho", s["ano"], "2019")
        ck("sugestão: tipo de versão pelo nome da pasta", s["versoes"][0]["tipo"], "bruto")
        ck("sugestão: a versão fica na pasta de etapa escolhida", s["versoes"][0]["pasta"], "2019/Mar Aberto/01_BRUTO")
        s2 = catalogo.sugerir("HD U", "2026/Rotas de Criação_Projeto Muda Surda_150926.LabD/CAM 2/M4ROOT/THMBNL")
        ck("sugestão: estrutura de câmera não vira título nem versão",
           (s2["titulo"], s2["versoes"][0]["pasta"]), ("Rotas de Criação Projeto Muda Surda", "2026/Rotas de Criação_Projeto Muda Surda_150926.LabD"))
        ck("sugestão de laboratório", catalogo.sugerir("HD Q", "2025/Entrevista Ernesto Gadelha_050225.CTD")["titulo"],
           "Entrevista Ernesto Gadelha")

        try:
            catalogo.gravar(p, {"titulo": " "}, [])
            ck("título obrigatório", "aceitou", "recusou")
        except ValueError:
            ck("título obrigatório", "recusou", "recusou")
        try:
            catalogo.gravar(p, {"titulo": "X", "ano": "19"}, [])
            ck("ano inválido", "aceitou", "recusou")
        except ValueError:
            ck("ano inválido", "recusou", "recusou")

        o = catalogo.gravar(p, {"titulo": "Mar Aberto", "ano": "2019", "tipo": "curta", "direcao": "Fulana"},
                            [{"tipo": "master", "disco": "HD A", "pasta": "2019/Mar Aberto/final"},
                             {"tipo": "bruto", "disco": "HD A", "pasta": "2019\\Mar Aberto\\01_BRUTO\\"},
                             {"tipo": "bruto", "disco": "HD A", "pasta": "2019/Mar Aberto/01_BRUTO"}])
        ck("versões normalizadas e sem repetição", [(v["tipo"], v["pasta"]) for v in o["versoes"]],
           [("master", "2019/Mar Aberto/final"), ("bruto", "2019/Mar Aberto/01_BRUTO")])

        r = catalogo.resumo_obra(p, catalogo.obter(p, o["id"]))
        ck("volume da obra vem do inventário", r["bytes"], 5000)
        ck("duração do master", r["duracao"], "10 min")
        ck("master protegido (também no HD B)", r["versoes_m"][0]["protegido_pct"], 100)
        ck("bruto só no HD A", r["versoes_m"][1]["protegido_pct"], 0)
        ck("situação: parcial", r["situacao"], "parcial")
        ck("HDs onde a obra existe", r["hds"], ["HD A", "HD B"])
        ck("ficha incompleta", (r["ficha"]["feitos"], r["ficha"]["faltam"][:1]), (4, ["Sinopse"]))

        catalogo.gravar(p, {"titulo": "Outro", "ano": "2021"}, [{"tipo": "master", "disco": "HD A", "pasta": "2021/Outro"}])
        catalogo.gravar(p, {"titulo": "Sem HD"}, [{"tipo": "master", "disco": "HD Z", "pasta": "x"}])
        lst = catalogo.listar(p)
        ck("ordem: mais recente primeiro", [x["titulo"] for x in lst["obras"]], ["Outro", "Mar Aberto", "Sem HD"])
        ck("linha do tempo", lst["por_ano"], [(2019, 1), (2021, 1)])
        ck("situações", (lst["por_situacao"]["risco"], lst["por_situacao"]["sem_dados"]), (1, 1))
        ck("busca sem acento", [x["titulo"] for x in catalogo.listar(p, busca="fulana mar")["obras"]], ["Mar Aberto"])
        ck("filtro por situação", [x["titulo"] for x in catalogo.listar(p, situacao="risco")["obras"]], ["Outro"])

        dentro = catalogo.obras_da_pasta(p, "HD A", "2019/Mar Aberto/final")
        ck("pasta catalogada reconhecida", [(x[0]["titulo"], x[2]) for x in dentro], [("Mar Aberto", True)])

        o2 = catalogo.gravar(p, {"titulo": "Mar Aberto (versão do diretor)", "ano": "2019"}, o["versoes"], oid=o["id"])
        ck("edição mantém id e data de criação", (o2["id"], o2["criado_em"]), (o["id"], o["criado_em"]))
        ck("cópia de segurança da versão anterior", (p / "catalogo.json.bak").exists(), True)

        csv_txt = catalogo.exportar_csv(p)
        ck("exporta Dublin Core", csv_txt.splitlines()[0].lstrip("﻿").split(",")[:3],
           ["dc:identifier", "dc:title", "dc:date"])
        ck("excluir", (catalogo.excluir(p, o["id"]), len(catalogo.carregar(p)["obras"])), (True, 2))
    print("RESULTADO:", "OK" if not falhas else f"FALHOU — {falhas}")
    return not falhas


if __name__ == "__main__":
    sys.exit(0 if verificar() else 1)
