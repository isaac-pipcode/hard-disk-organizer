#!/usr/bin/env python3
"""Nomes de HD parecidos: em campo o mesmo HD virou "HD_R" e "HD R", "HDT04" e
"HD T04" — o painel precisa avisar antes de criar um segundo nome."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scanner"))
import nomes  # noqa: E402

CONHECIDAS = ["HD R", "HD T04", "T01", "HD EDICAO A", "TRANSPORTE A"]
CASOS = [
    ("HD_R", ["HD R"]), ("hd-r", ["HD R"]), ("HDT04", ["HD T04"]), ("HD T01", ["T01"]),
    ("HD EDIÇÃO A", ["HD EDICAO A"]),       # acento não faz outro HD
    ("HD EDICAO_A", ["HD EDICAO A"]), ("HD R", []), ("HD RR", []), ("", []), ("TRANSPORTE  A", ["TRANSPORTE A"]),
]


def main():
    falhas = [(e, nomes.parecidas(e, CONHECIDAS), esp) for e, esp in CASOS if nomes.parecidas(e, CONHECIDAS) != esp]
    for f in falhas:
        print("FALHA:", f)
    print("RESULTADO:", "OK" if not falhas else "FALHOU")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
