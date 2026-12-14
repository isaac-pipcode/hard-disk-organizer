"""
Atualização automática do PreservaScan.exe.

Como funciona (sem o operador baixar nada):

  1. Ao abrir o programa, em segundo plano, consulta a última Release pública no
     GitHub. Se a versão for MAIS NOVA que a deste .exe, baixa o PreservaScan.exe
     para "PreservaScan.novo.exe", ao lado do programa, e confere o SHA-256 que o
     próprio GitHub publica para o arquivo. Arquivo que não confere é apagado.
  2. Na PRÓXIMA vez que o programa abrir (ou no botão "Reiniciar agora", fora de
     varredura), a troca acontece: o .exe atual inicia o .novo com
     --instalar-atualizacao e se fecha; o .novo espera o antigo terminar, copia a si
     mesmo por cima do PreservaScan.exe, abre o programa atualizado e se fecha. O
     programa atualizado apaga o .novo.

  Um .exe em uso não pode ser sobrescrito no Windows — por isso a troca é feita por
  outro processo, depois que o antigo fecha. Se algo falhar, o programa abre na
  versão que já estava (nada se perde: inventários e catálogo ficam em manifestos/).

Só roda no .exe empacotado (no código-fonte não há o que trocar). Pode ser
desligada no painel (Configuração) ou com PRESERVASCAN_ATUALIZAR=0 no .env.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from versao import VERSAO

REPO = "isaac-pipcode/hard-disk-organizer"
API_ULTIMA = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "PreservaScan.exe"
NOVO = "PreservaScan.novo.exe"          # termina em .exe: o Windows o executa como programa
PENDENTE = "atualizacao_pendente.json"
PREFERENCIA = "atualizacao.json"
LOG = "atualizacao.log"
ARG_INSTALAR = "--instalar-atualizacao"
MAX_TENTATIVAS = 3          # trocas que falharam seguidas: desiste dessa versão baixada

ESTADO = {"situacao": "parada", "versao_nova": None, "baixado": 0, "total": 0,
          "erro": None, "verificado_em": None, "notas": ""}
_LOCK = threading.Lock()


# ------------------------------------------------------------------ utilidades

def versao_tupla(v):
    """'v0.8.6' -> (0, 8, 6). Qualquer outra coisa ('desenvolvimento') -> None."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def mais_nova(remota, atual=None):
    r, a = versao_tupla(remota), versao_tupla(atual or VERSAO)
    return bool(r and a and r > a)


def empacotado():
    return bool(getattr(sys, "frozen", False))


def pasta_programa():
    return Path(sys.executable).parent if empacotado() else Path(__file__).parent


def exe_atual():
    return Path(sys.executable)


def _log(pasta, msg):
    try:
        with open(Path(pasta) / LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def automatica(pasta=None):
    """Ligada por padrão. Desliga com PRESERVASCAN_ATUALIZAR=0 ou pelo painel."""
    if (os.environ.get("PRESERVASCAN_ATUALIZAR") or "").strip().lower() in ("0", "nao", "não", "false", "off"):
        return False
    try:
        pref = json.loads((Path(pasta or pasta_programa()) / PREFERENCIA).read_text(encoding="utf-8"))
        return bool(pref.get("automatica", True))
    except Exception:
        return True


def definir_automatica(ligada, pasta=None):
    (Path(pasta or pasta_programa()) / PREFERENCIA).write_text(
        json.dumps({"automatica": bool(ligada)}, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------ consulta e download

def _abrir(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "PRESERVA-SCAN-atualizador",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def consultar(abrir=_abrir, timeout=10):
    """A última Release publicada: {versao, url, tamanho, sha256, notas, publicada_em}.
    sha256 None se o GitHub não informou (aí NÃO se instala)."""
    with abrir(API_ULTIMA, timeout) as r:
        rel = json.loads(r.read().decode("utf-8"))
    asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET), None)
    if asset is None:
        raise ValueError(f"A versão {rel.get('tag_name')} não tem o {ASSET}.")
    digest = asset.get("digest") or ""
    return {"versao": rel.get("tag_name"), "url": asset.get("browser_download_url"),
            "tamanho": int(asset.get("size") or 0),
            "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
            "notas": (rel.get("body") or "")[:2000], "publicada_em": rel.get("published_at")}


def baixar(info, pasta, abrir=_abrir, progresso=None, timeout=60):
    """Baixa o .exe novo para <pasta>/PreservaScan.novo.exe conferindo tamanho e
    SHA-256 e registra a atualização pendente. Devolve o caminho do .novo."""
    if not info.get("sha256"):
        raise ValueError("O GitHub não informou o SHA-256 do arquivo: sem como conferir, não instala.")
    pasta = Path(pasta)
    parcial, novo = pasta / (ASSET + ".baixando"), pasta / NOVO
    h, feito = hashlib.sha256(), 0
    try:
        with abrir(info["url"], timeout) as r, open(parcial, "wb") as f:
            while True:
                bloco = r.read(256 * 1024)
                if not bloco:
                    break
                f.write(bloco)
                h.update(bloco)
                feito += len(bloco)
                if progresso:
                    progresso(feito, info.get("tamanho") or 0)
        if info.get("tamanho") and feito != info["tamanho"]:
            raise ValueError(f"Download incompleto ({feito} de {info['tamanho']} bytes).")
        if h.hexdigest() != info["sha256"]:
            raise ValueError("O arquivo baixado não confere com o SHA-256 publicado.")
        os.replace(parcial, novo)
    except BaseException:
        try:
            parcial.unlink()
        except OSError:
            pass
        raise
    (pasta / PENDENTE).write_text(json.dumps(
        {"versao": info["versao"], "sha256": info["sha256"], "baixada_em": time.strftime("%Y-%m-%dT%H:%M:%S"),
         "tentativas": 0, "notas": info.get("notas", "")}, ensure_ascii=False, indent=2), encoding="utf-8")
    return novo


def pendente(pasta, atual=None):
    """A atualização baixada e ÍNTEGRA, se é mais nova que a versão em uso; senão None.
    Restos que não servem mais (versão já instalada, arquivo corrompido, trocas
    que falharam demais) são apagados."""
    pasta = Path(pasta)
    arq, novo = pasta / PENDENTE, pasta / NOVO
    if not arq.exists():
        return None
    try:
        p = json.loads(arq.read_text(encoding="utf-8"))
        valida = (mais_nova(p.get("versao"), atual) and novo.exists()
                  and p.get("tentativas", 0) < MAX_TENTATIVAS and _sha256(novo) == p.get("sha256"))
    except Exception:
        valida = False
    if valida:
        return p
    limpar(pasta)
    return None


def limpar(pasta):
    for nome in (PENDENTE, NOVO, ASSET + ".baixando"):
        try:
            (Path(pasta) / nome).unlink()
        except OSError:
            pass


def verificar_e_baixar(pasta=None, abrir=_abrir):
    """Roda em segundo plano ao abrir o painel (e no botão "Verificar agora")."""
    pasta = Path(pasta or pasta_programa())
    if not _LOCK.acquire(blocking=False):
        return ESTADO
    try:
        ESTADO.update(situacao="verificando", erro=None)
        p = pendente(pasta)
        if p:
            ESTADO.update(situacao="pronta", versao_nova=p["versao"], notas=p.get("notas", ""))
            return ESTADO
        try:
            info = consultar(abrir)
        except Exception as e:
            ESTADO.update(situacao="offline", erro=f"Sem acesso ao GitHub agora ({type(e).__name__}).")
            return ESTADO
        ESTADO["verificado_em"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        if not mais_nova(info["versao"]):
            ESTADO.update(situacao="em_dia", versao_nova=None)
            return ESTADO
        ESTADO.update(situacao="baixando", versao_nova=info["versao"], baixado=0,
                      total=info["tamanho"], notas=info.get("notas", ""))
        try:
            baixar(info, pasta, abrir, progresso=lambda f, t: ESTADO.update(baixado=f, total=t))
        except PermissionError:
            ESTADO.update(situacao="erro", erro="Sem permissão para gravar na pasta do programa. "
                          "Coloque o PreservaScan.exe numa pasta sua (ex.: Documentos).")
            return ESTADO
        except Exception as e:
            ESTADO.update(situacao="erro", erro=f"{type(e).__name__}: {e}")
            _log(pasta, f"download {info['versao']} falhou: {type(e).__name__}: {e}")
            return ESTADO
        _log(pasta, f"{info['versao']} baixada e conferida (SHA-256 ok)")
        ESTADO.update(situacao="pronta")
        return ESTADO
    finally:
        _LOCK.release()


def iniciar_em_segundo_plano():
    if empacotado() and automatica():
        threading.Thread(target=verificar_e_baixar, daemon=True).start()
    elif empacotado():
        ESTADO.update(situacao="desligada")
    else:
        ESTADO.update(situacao="codigo_fonte")


# ------------------------------------------------------------------ troca do .exe

def _lancar(args, janela=False):
    """Inicia um processo independente deste. janela=True: com a janela preta
    própria (o programa de verdade — é por ela que o operador o fecha);
    False: sem janela (o instalador, que só troca o arquivo)."""
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | (
            subprocess.CREATE_NEW_CONSOLE if janela else subprocess.CREATE_NO_WINDOW)
    subprocess.Popen(args, creationflags=flags, close_fds=True, cwd=str(Path(args[0]).parent))


def _abrir_programa(args):
    _lancar(args, janela=True)


def aplicar(pasta=None, exe=None, pid=None, lancar=_lancar):
    """Se há atualização pronta: inicia o .novo para fazer a troca e devolve True —
    quem chamou deve ENCERRAR em seguida. Senão devolve False."""
    pasta = Path(pasta or pasta_programa())
    p = pendente(pasta)
    if not p:
        return False
    p["tentativas"] = p.get("tentativas", 0) + 1
    (pasta / PENDENTE).write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    novo = pasta / NOVO
    _log(pasta, f"aplicando {p['versao']} (tentativa {p['tentativas']})")
    lancar([str(novo), ARG_INSTALAR, str(pid or os.getpid()), str(exe or exe_atual())])
    return True


def _esperar_fim(pid, limite=60):
    """Espera o processo `pid` terminar (o .exe antigo precisa estar fechado)."""
    fim = time.time() + limite
    if os.name == "nt":
        import ctypes
        SYNCHRONIZE = 0x00100000
        h = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
        if not h:
            return True                      # já terminou
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(h, int(limite * 1000)) == 0
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    while time.time() < fim:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return True
        time.sleep(0.3)
    return False


def instalar(pid, alvo, origem=None, esperar=_esperar_fim, lancar=_abrir_programa, pausa=1.0):
    """Roda no .exe NOVO (iniciado com --instalar-atualizacao): espera o antigo
    fechar, copia a si mesmo por cima dele e abre o programa atualizado.
    Se não conseguir, abre a versão antiga — o operador nunca fica sem programa."""
    alvo = Path(alvo)
    origem = Path(origem or sys.executable)
    pasta = alvo.parent
    esperar(pid)
    tmp = alvo.with_name(alvo.name + ".trocando")
    ok = False
    # O processo do .exe onefile tem um "pai" (o carregador do PyInstaller) que
    # fecha um instante depois; o antivírus também pode segurar o arquivo. Tenta de novo.
    for _ in range(30):
        try:
            shutil.copy2(origem, tmp)
            os.replace(tmp, alvo)
            ok = True
            break
        except OSError as e:
            erro = e
            time.sleep(pausa)
    if ok:
        _log(pasta, f"trocado: {alvo.name} atualizado")
    else:
        _log(pasta, f"troca falhou ({type(erro).__name__}: {erro}); abrindo a versão anterior")
        try:
            tmp.unlink()
        except OSError:
            pass
    lancar([str(alvo)])
    return ok


def arrumar_depois_de_atualizar(pasta=None, atual=None):
    """No programa já atualizado: apaga o .novo e o registro pendente (em segundo
    plano, porque o instalador pode levar um instante para fechar)."""
    pasta = Path(pasta or pasta_programa())
    arq = pasta / PENDENTE
    if not arq.exists():
        return
    try:
        p = json.loads(arq.read_text(encoding="utf-8"))
    except Exception:
        p = {}
    if mais_nova(p.get("versao"), atual):
        return                                # ainda pendente (troca falhou): tenta na próxima

    def _apagar():
        for _ in range(20):
            limpar(pasta)
            if not (pasta / NOVO).exists():
                _log(pasta, f"em uso a versão {atual or VERSAO}")
                return
            time.sleep(1)
    threading.Thread(target=_apagar, daemon=True).start()
