"""
Convenção de nomes dos arquivos de cada HD na pasta de manifestos — um só lugar
para ela (varredura, Acervo, pacote de envio e importação usam daqui):

  manifesto_<etiqueta>.jsonl            inventário
  disco_<etiqueta>.json                 ficha física / estado do HD
  operacao_<etiqueta>_<data>.log        registro de cada operação
"""
import glob
import os
import time
from pathlib import Path


def manifesto(pasta, etiqueta):
    return Path(pasta) / f"manifesto_{etiqueta}.jsonl"


def ficha(pasta, etiqueta):
    return Path(pasta) / f"disco_{etiqueta}.json"


def registros(pasta, etiqueta):
    """Registros de operação deste HD, do mais antigo ao mais novo."""
    padrao = os.path.join(glob.escape(str(pasta)), f"operacao_{glob.escape(etiqueta)}_*.log")
    return [Path(p) for p in sorted(glob.glob(padrao))]


def manifestos(pasta):
    """{etiqueta: caminho} dos inventários da pasta, em ordem alfabética."""
    pasta = Path(pasta)
    if not pasta.is_dir():
        return {}
    achados = {a.name[len("manifesto_"):-len(".jsonl")]: a for a in pasta.glob("manifesto_*.jsonl")}
    return dict(sorted(achados.items(), key=lambda kv: kv[0].lower()))


def novo_registro(pasta, etiqueta):
    return Path(pasta) / f"operacao_{etiqueta}_{time.strftime('%Y%m%d_%H%M%S')}.log"


def chave_etiqueta(etiqueta):
    """Forma "comparável" do nome de um HD: sem espaços, _, -, . e sem o prefixo
    "HD" e sem acento — "HD_R", "HD R" e "hd-r" viram "R"; "HDT04" e "HD T04"
    viram "T04"; "EDIÇÃO" e "EDICAO" são iguais.
    Em campo, o mesmo HD ganhou nomes assim em leituras diferentes, e cada nome
    virou um "HD" separado nos relatórios."""
    import unicodedata
    sem_acento = unicodedata.normalize("NFKD", str(etiqueta or "")).encode("ascii", "ignore").decode()
    k = "".join(ch for ch in sem_acento.upper() if ch.isalnum())
    return k[2:] if k.startswith("HD") and len(k) > 2 else k


def parecidas(etiqueta, conhecidas):
    """Nomes já usados que são o MESMO nome escrito de outro jeito."""
    etiqueta = (etiqueta or "").strip()
    alvo = chave_etiqueta(etiqueta)
    if not alvo:
        return []
    return sorted(e for e in conhecidas if e != etiqueta and chave_etiqueta(e) == alvo)
