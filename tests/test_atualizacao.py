#!/usr/bin/env python3
"""Atualização automática do .exe: só instala versão MAIS NOVA, só com SHA-256
conferido, troca o .exe por outro processo e, se falhar, abre a versão anterior."""
import hashlib
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scanner"))
import atualizacao as at  # noqa: E402

EXE_NOVO = b"MZ" + b"programa novo " * 5000
SHA = hashlib.sha256(EXE_NOVO).hexdigest()


def _release(tag="v9.9.9", digest="sha256:" + SHA, tamanho=len(EXE_NOVO)):
    return {"tag_name": tag, "body": "Novidades", "published_at": "2026-12-20T10:00:00Z",
            "assets": [{"name": "PreservaScan.exe", "size": tamanho, "digest": digest,
                        "browser_download_url": "https://exemplo/PreservaScan.exe"}]}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _abrir(release, corpo=EXE_NOVO):
    def abrir(url, timeout):
        if url == at.API_ULTIMA:
            return _Resp(json.dumps(release).encode())
        return _Resp(corpo)
    return abrir


def verificar():
    falhas = []

    def ck(nome, got, exp):
        print(f"  [{'OK ' if got == exp else 'FALHA'}] {nome}: {got!r}")
        if got != exp:
            falhas.append(nome)

    ck("compara versões", (at.mais_nova("v0.8.10", "v0.8.9"), at.mais_nova("v0.8.6", "v0.8.6"),
                           at.mais_nova("v0.8.5", "v0.8.6"), at.mais_nova("v1.0.0", "desenvolvimento")),
       (True, False, False, False))

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        info = at.consultar(_abrir(_release()))
        ck("lê a release e o SHA-256 do GitHub", (info["versao"], info["sha256"]), ("v9.9.9", SHA))

        novo = at.baixar(info, p, _abrir(_release()))
        ck("baixa para .novo", novo.read_bytes() == EXE_NOVO, True)
        ck("registra pendente", at.pendente(p, "v0.8.6")["versao"], "v9.9.9")
        ck("versão igual à em uso não é pendente (e é limpa)", (at.pendente(p, "v9.9.9"), novo.exists()), (None, False))

        try:
            at.baixar(info, p, _abrir(_release(), corpo=EXE_NOVO[:-1] + b"X"))
            ck("SHA diferente é recusado", "aceitou", "recusou")
        except ValueError:
            ck("SHA diferente é recusado", "recusou", "recusou")
        ck("nada fica para trás", sorted(x.name for x in p.iterdir()), [])
        try:
            at.baixar(at.consultar(_abrir(_release(digest=None))), p, _abrir(_release()))
            ck("sem SHA publicado não instala", "aceitou", "recusou")
        except ValueError:
            ck("sem SHA publicado não instala", "recusou", "recusou")

        # verificar_e_baixar com o ESTADO do painel
        at.VERSAO = "v0.8.6"                  # como se fosse o .exe v0.8.6
        est = at.verificar_e_baixar(p, _abrir(_release()))
        ck("estado: pronta", (est["situacao"], est["versao_nova"]), ("pronta", "v9.9.9"))
        est = at.verificar_e_baixar(p, _abrir(_release(tag="v0.8.6")))
        ck("já baixada: continua pronta sem baixar de novo", est["situacao"], "pronta")

        def sem_rede(url, timeout):
            raise OSError("sem rede")
        at.limpar(p)
        ck("sem internet: offline, sem erro", at.verificar_e_baixar(p, sem_rede)["situacao"], "offline")
        ck("em dia", at.verificar_e_baixar(p, _abrir(_release(tag="v0.8.6")))["situacao"], "em_dia")

        # aplicar: lança o .novo com os argumentos de instalação
        at.baixar(info, p, _abrir(_release()))
        lancados = []
        exe = p / "PreservaScan.exe"
        exe.write_bytes(b"MZ antigo")
        ok = at.aplicar(p, exe=exe, pid=4242, lancar=lancados.append)
        ck("aplicar lança o .novo como instalador", (ok, lancados[0][1:3], Path(lancados[0][0]).name),
           (True, [at.ARG_INSTALAR, "4242"], "PreservaScan.novo.exe"))

        # instalar (no .exe novo): copia por cima e abre o atualizado
        abertos = []
        ok = at.instalar(4242, exe, origem=p / "PreservaScan.novo.exe", esperar=lambda pid: True,
                         lancar=abertos.append, pausa=0)
        ck("instalar troca o .exe e abre o programa", (ok, exe.read_bytes() == EXE_NOVO, Path(abertos[0][0]).name),
           (True, True, "PreservaScan.exe"))

        # falhas repetidas: depois de 3 tentativas a versão baixada é descartada
        for _ in range(at.MAX_TENTATIVAS):
            at.aplicar(p, exe=exe, pid=1, lancar=lambda a: None)
        ck("desiste após 3 trocas falhas", (at.aplicar(p, exe=exe, pid=1, lancar=lambda a: None),
                                           (p / "PreservaScan.novo.exe").exists()), (False, False))

        # troca impossível: abre a versão anterior mesmo assim
        abertos = []
        ok = at.instalar(1, p / "pasta_que_nao_existe" / "PreservaScan.exe", origem=exe,
                         esperar=lambda pid: True, lancar=abertos.append, pausa=0)
        ck("se não conseguir trocar, abre o que havia", (ok, len(abertos)), (False, 1))

        at.definir_automatica(False, p)
        ck("pode ser desligada", at.automatica(p), False)
    print("RESULTADO:", "OK" if not falhas else f"FALHOU — {falhas}")
    return not falhas


if __name__ == "__main__":
    sys.exit(0 if verificar() else 1)
