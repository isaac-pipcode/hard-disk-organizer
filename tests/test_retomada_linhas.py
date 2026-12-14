#!/usr/bin/env python3
"""Linhas repetidas do mesmo caminho (varredura retomada / complementação) não podem
contar duas vezes nem virar "cópia de si mesmo" no plano de deduplicação."""
import json
import sys
import tempfile
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_RAIZ / "scanner"))
import relatorio  # noqa: E402
import dedup  # noqa: E402
import consolidado  # noqa: E402

A, B = "a" * 64, "b" * 64
LINHAS = [
    {"disco_label": "HD-R", "caminho": "obra/filme.mov", "nome": "filme.mov", "sha256": A, "tamanho_bytes": 1000},
    {"disco_label": "HD-R", "caminho": "obra/foto.jpg", "nome": "foto.jpg", "sha256": B, "tamanho_bytes": 10},
    # retomada: reescreve as duas linhas (a segunda agora com formato)
    {"disco_label": "HD-R", "caminho": "obra/filme.mov", "nome": "filme.mov", "sha256": A, "tamanho_bytes": 1000},
    {"disco_label": "HD-R", "caminho": "obra\\foto.jpg", "nome": "foto.jpg", "sha256": B, "tamanho_bytes": 10,
     "formato": "JPEG"},
]


def verificar():
    falhas = []
    with tempfile.TemporaryDirectory() as td:
        man = Path(td) / "m"; man.mkdir()
        with open(man / "manifesto_HD-R.jsonl", "w", encoding="utf-8") as f:
            for r in LINHAS:
                f.write(json.dumps(r) + "\n")
            f.write("{quebrada\n\n")
        regs = list(relatorio._linhas(man / "manifesto_HD-R.jsonl"))
        if len(regs) != 2:
            falhas.append(f"_linhas devolveu {len(regs)} registros (esperado 2)")
        if [r for r in regs if r.get("nome") == "foto.jpg"][0].get("formato") != "JPEG":
            falhas.append("a última linha do caminho deveria prevalecer")
        a = relatorio.analisar(man)
        if a["arquivos"] != 2 or a["bytes"] != 1010:
            falhas.append(f"totais inflados: {a['arquivos']} arquivos / {a['bytes']} B")
        res = dedup.planejar(man, Path(td) / "d", min_copias=2, min_discos=2)
        if res["grupos_com_duplicata"] != 0:
            falhas.append("dedup viu %d grupo(s) de cópia de si mesmo" % res["grupos_com_duplicata"])
        c = consolidado.analisar(man)
        if c["por_disco"]["HD-R"][1] != 1010:
            falhas.append("consolidado inflado")
    for v, esp in ((0, "0 B"), (999, "999 B"), (4 * 10**12, "4 TB"), (46_500_000_000_000, "46,5 TB"),
                   (1_536_000_000, "1,5 GB")):
        if relatorio.humano(v) != esp:
            falhas.append(f"humano({v}) = {relatorio.humano(v)!r}, esperado {esp!r}")
    for f in falhas:
        print("FALHA:", f)
    print("OK" if not falhas else f"{len(falhas)} falha(s)")
    return not falhas


if __name__ == "__main__":
    sys.exit(0 if verificar() else 1)
