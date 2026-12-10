#!/usr/bin/env python3
"""Operate Google Colab through the official CLI and time-bound paid sessions."""
from __future__ import annotations

import argparse
from contextlib import closing, nullcontext
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
if __package__ in {None, ""}:
    sys.path.insert(0, str(ROOT))

from linux.lib.desktop_entries import desktop_directory, desktop_exec_path
from linux.ai import colab_models

PACKAGE = "google-colab-cli==0.8.1"
COLAB_URL = "https://colab.research.google.com/"
UV_URL = "https://docs.astral.sh/uv/getting-started/installation/"
ACCELERATORS = ("CPU", "T4", "L4", "A100", "H100", "G4")
SCRIPT_SUFFIXES = (".py", ".ipynb", ".sh")
SHORTCUT_NAME = "Google Colab.desktop"
LEASE_NAME = re.compile(r"pz-[a-z0-9][a-z0-9-]{0,23}-[0-9a-f]{12}")
USAGE = re.compile(
    r"Current balance: (-?\d+(?:\.\d+)?) compute units\s+"
    r"Usage rate: (\d+(?:\.\d+)?)/hr\s+Active assignments: (\d+)"
)
SESSION = re.compile(r"^\[(.+?)\] \S+ \| Hardware: (.+?) \| Shape: (.+?) \| Variant: (\w+)"
                     r"(?: \| Status: (\w+)(?: \([^\n]*\))?)?$", re.M)
PROBE = ("%%bash\n"
         "nvidia-smi --query-gpu=name,memory.total,compute_cap,driver_version --format=csv\n")


class ColabError(Exception):
    def __init__(self, message: str, code: str = "error"):
        super().__init__(message)
        self.code = code


def cli_env() -> dict[str, str]:
    return {**os.environ, "COLAB_CLI_ASSIGN_RETRIES": "0", "COLAB_CLI_REQUEST_TIMEOUT": "30",
            "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "TERM": "dumb"}


def find_tool(name: str) -> str | None:
    dirs = [os.environ.get("UV_TOOL_BIN_DIR"), os.environ.get("PZ_LOCAL_BIN"),
            str(Path.home() / ".local/bin")]
    return shutil.which(name) or next(
        (path for directory in dirs if directory and (path := shutil.which(name, path=directory))),
        None,
    )


def oauth_url(output: str) -> str | None:
    for value in re.findall(r"^\s*(https://accounts\.google\.com/\S+)\s*$", output, re.M):
        url = urlsplit(value)
        if url.netloc == "accounts.google.com" and url.path in {"/o/oauth2/auth", "/o/oauth2/v2/auth"} and url.query:
            return value
    return None


def parse_usage(output: str) -> dict:
    match = USAGE.search(output)
    if not match:
        raise ColabError("O Colab respondeu sem informar saldo e consumo.")
    return {"balance": match[1], "rate": match[2], "active": int(match[3])}


def existing_shortcut(path: Path, content: str) -> bool:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise ColabError("O item existente na Área de trabalho foi preservado.") from exc
    expected = content.encode("utf-8")
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or os.read(fd, len(expected) + 1) != expected):
            raise ColabError("Já existe um item diferente chamado Google Colab na Área de trabalho.")
        if stat.S_IMODE(info.st_mode) != 0o755:
            os.fchmod(fd, 0o755)
    finally:
        os.close(fd)
    return True


def install_desktop_shortcut() -> Path:
    home = Path.home()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    desktop = desktop_directory(home, config)
    if not desktop.is_absolute() or desktop.resolve() == home.resolve() or not desktop.is_dir():
        raise ColabError("A pasta Área de trabalho não está disponível para criar o atalho.")
    # A managed user install keeps this symlink stable across releases.
    current = ROOT.parent.parent / "current"
    root = current if ROOT.parent.name == "releases" and current.resolve() == ROOT else ROOT
    entrypoint = root / "linux/pz"
    if not entrypoint.is_file() or any(ord(char) < 32 for char in str(entrypoint)):
        raise ColabError("O caminho do PhaseZero não pode ser usado no atalho.")
    target = desktop / SHORTCUT_NAME
    content = ("[Desktop Entry]\nType=Application\nName=Google Colab\n"
               "Comment=Gerenciar sessões Google Colab no PhaseZero\n"
               f'Exec=bash "{desktop_exec_path(entrypoint)}" ui native --colab\n'
               "Icon=applications-science\nTerminal=false\nX-PhaseZero-Managed=google-colab\n")
    if existing_shortcut(target, content):
        return target
    fd, name = tempfile.mkstemp(prefix=".phasezero-colab-", dir=desktop)
    staged = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fchmod(fd, 0o755)
            os.fsync(fd)
        try:
            os.link(staged, target)
        except FileExistsError:
            if not existing_shortcut(target, content):
                raise ColabError("O atalho mudou durante a criação. Atualize a conta para tentar novamente.")
    finally:
        staged.unlink(missing_ok=True)
    return target


def invoke(args: list[str], *, timeout: int = 90):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                              env=cli_env(), timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ColabError("Tempo de resposta esgotado. Confira as sessões no Colab.", "timeout") from exc


def colab(*args: str, timeout: int = 90):
    executable = find_tool("colab")
    if not executable:
        raise ColabError("Instale o Google Colab CLI primeiro.", "missing-cli")
    return invoke([executable, *args], timeout=timeout)


def run_workload(args: list[str], code: str | None, timeout: int) -> tuple[int, str]:
    executable = find_tool("colab")
    if not executable:
        raise ColabError("Instale o Google Colab CLI primeiro.", "missing-cli")
    # Keep only the latest output in memory, even for verbose training jobs.
    # Input is prepared on disk so a child blocked on stdin cannot delay the deadline.
    source = (tempfile.TemporaryFile(mode="w+t", encoding="utf-8", dir=state_dir())
              if code is not None else nullcontext(subprocess.DEVNULL))
    deadline = time.monotonic() + timeout
    tail = bytearray()
    with source as stream:
        if code is not None:
            stream.write(code)
            stream.seek(0)
        with subprocess.Popen([executable, *args], stdin=stream, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=cli_env()) as process, \
                selectors.DefaultSelector() as output:
            assert process.stdout is not None
            output.register(process.stdout, selectors.EVENT_READ)
            try:
                while output.select(max(0, deadline - time.monotonic())):
                    chunk = os.read(process.stdout.fileno(), 16384)
                    if not chunk:
                        exit_code = process.wait(timeout=max(0, deadline - time.monotonic()))
                        return exit_code, tail.decode(errors="replace")
                    tail.extend(chunk)
                    del tail[:-16000]
                    if time.monotonic() >= deadline:
                        break
            except subprocess.TimeoutExpired:
                pass
            finally:
                if process.poll() is None:
                    process.kill()
    raise ColabError("Prazo da sessão atingido durante a execução.", "timeout")


def check(result, message: str) -> str:
    # Never surface OAuth URLs, exception bodies or CLI debug output from failed operations.
    output = result.stdout
    if oauth_url(output) or "Enter the authorization code:" in output:
        raise ColabError("Conecte sua conta Google para continuar.", "login")
    if result.returncode == 0:
        return output
    if re.search(r"HTTP (502|503|504)|allocation request .*timed out", output, re.I):
        raise ColabError("Alocação indisponível. Abra um notebook no Colab com a mesma conta. "
                         "Aceite os termos se aparecerem e confira as sessões antes de tentar de novo. "
                         "A GPU também pode estar sem capacidade.", "allocation-unavailable")
    if "Backend rejected accelerator" in output or "Allocation refused" in output:
        raise ColabError("O Colab recusou a alocação. Confira a cota, o acesso à GPU e as sessões ativas.",
                         "allocation-refused")
    raise ColabError(message)


def account_usage(*, create_shortcut: bool = False) -> dict:
    payload = parse_usage(check(colab("usage"), "Não foi possível conferir a conta e o saldo."))
    if create_shortcut:
        try:
            payload["shortcut"] = str(install_desktop_shortcut())
        except (ColabError, OSError) as exc:
            payload["shortcutError"] = str(exc) if isinstance(exc, ColabError) else (
                "Não foi possível gravar o atalho do Google Colab na Área de trabalho."
            )
    return payload


def state_dir() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "phasezero/colab"


def lease_path(name: str) -> Path:
    if not LEASE_NAME.fullmatch(name):
        raise ColabError("Selecione uma sessão criada pelo PhaseZero.")
    return state_dir() / f"{name}.json"


def read_lease(name: str) -> dict | None:
    try:
        return json.loads(lease_path(name).read_text())
    except FileNotFoundError:
        return None


def local_leases() -> list[dict]:
    return [lease for path in sorted(state_dir().glob("pz-*.json"))
            if LEASE_NAME.fullmatch(path.stem) and (lease := read_lease(path.stem))]


def lease_started_at(lease: dict) -> int:
    if "startedAt" in lease:
        return lease["startedAt"]
    # Older ready records were last written immediately after allocation.
    return min(int(lease_path(lease["name"]).stat().st_mtime), lease["deadline"])


def record_usage(lease: dict, ended_at: int) -> None:
    with closing(sqlite3.connect(state_dir() / "usage.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS usage (name TEXT PRIMARY KEY, started INTEGER, ended INTEGER)")
        db.execute("INSERT OR IGNORE INTO usage VALUES (?, ?, ?)",
                   (lease["name"], lease_started_at(lease), ended_at))


def usage_clock(since: int | None, now: int) -> dict:
    leases = [lease for lease in local_leases() if lease["state"] == "ready"]
    history = state_dir() / "usage.sqlite3"
    total = since_login = 0
    if history.is_file():
        with closing(sqlite3.connect(f"{history.resolve().as_uri()}?mode=ro", uri=True, timeout=0.05)) as db:
            db.execute("BEGIN")  # Read totals and settled leases from the same snapshot.
            total, since_login = db.execute(
                "SELECT COALESCE(SUM(MAX(0, ended - started)), 0), "
                "COALESCE(SUM(MAX(0, ended - MAX(started, ?))), 0) FROM usage", (since or 0,)
            ).fetchone()
            leases = [lease for lease in leases if not db.execute(
                "SELECT 1 FROM usage WHERE name = ?", (lease["name"],)
            ).fetchone()]
    running = []
    for lease in leases:
        try:
            started = lease_started_at(lease)
        except FileNotFoundError:
            continue  # The watchdog just removed a lease from an older version.
        end = min(now, lease["deadline"])
        elapsed = max(0, end - started)
        total += elapsed
        since_login += max(0, end - max(started, since or 0))
        running.append({"gpu": lease["gpu"], "elapsed": elapsed, "expired": now >= lease["deadline"]})
    return {"total": total, "sinceLogin": since_login if since is not None else None, "running": running}


def desktop_login_at() -> int | None:
    try:
        result = invoke(["systemctl", "--user", "--timestamp=unix", "show", "graphical-session.target",
                         "--property=ActiveEnterTimestamp", "--value"], timeout=2)
    except (ColabError, OSError):
        return None
    value = result.stdout.strip()
    return int(value[1:]) if result.returncode == 0 and re.fullmatch(r"@[1-9][0-9]*", value) else None


def write_lease(lease: dict) -> None:
    path = lease_path(lease["name"])
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(lease, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def lease_lock(name: str):
    lease_path(name)
    folder = state_dir()
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Reuse a bounded set of lock files, even after the session records are gone.
    stream = (folder / f"lease-{name[-1]}.lock").open("a")
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        stream.close()
        raise ColabError("Outra alteração de sessão está em andamento. Tente novamente.") from exc
    return stream


def timer_ready() -> bool:
    if not sys.platform.startswith("linux") or not find_tool("systemd-run") or not find_tool("systemctl"):
        return False
    return invoke(["systemctl", "--user", "show", "--property=Version", "--value"],
                  timeout=5).returncode == 0


def schedule(name: str, minutes: int) -> None:
    env_args = [f"--setenv={key}={os.environ[key]}" for key in (
        "HOME", "PATH", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
        "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "UV_TOOL_BIN_DIR", "PZ_LOCAL_BIN",
    ) if os.environ.get(key)]
    result = invoke(["systemd-run", "--user", "--quiet", "--collect", f"--unit={name}",
                     f"--on-active={minutes}min", "--timer-property=AccuracySec=1s",
                     *env_args, sys.executable, str(Path(__file__).resolve()), "_reap", name], timeout=10)
    if result.returncode:
        raise ColabError("O agendador do usuário não armou o encerramento. Nenhuma VM foi solicitada.")


def local_status() -> dict:
    try:
        watchdog = timer_ready()
    except ColabError:
        watchdog = False
    return {"installed": bool(find_tool("colab")), "uv": bool(find_tool("uv")),
            "watchdog": watchdog, "platform": sys.platform}


def install() -> dict:
    if find_tool("colab"):
        return local_status()
    uv = find_tool("uv")
    if not uv:
        raise ColabError("Instale o uv seguindo o guia oficial e volte para atualizar.")
    result = invoke([uv, "--no-config", "tool", "install", "--default-index", "https://pypi.org/simple",
                     PACKAGE], timeout=240)
    if result.returncode or not find_tool("colab"):
        raise ColabError("Instalação do Colab CLI falhou. Confira a rede, o Python 3.12+ e o diretório de ferramentas do uv.")
    return local_status()


def session_list() -> dict:
    leases = local_leases()
    try:
        output = check(colab("sessions"), "Não foi possível consultar as sessões.")
    except ColabError as exc:
        return {"leases": leases, "remote": None, "error": str(exc), "code": exc.code}
    remote = [{"name": row[1], "hardware": row[2], "shape": row[3]} for row in SESSION.finditer(output)]
    if not remote and "No active sessions found on server." not in output:
        return {"leases": leases, "remote": None, "error": "Formato da lista do Colab não reconhecido."}
    return {"leases": leases, "remote": remote}


def start(label: str, gpu: str, minutes: int) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", label):
        raise ColabError("Use até 24 caracteres no nome: letras minúsculas, números ou hífens.")
    if not 5 <= minutes <= 120:
        raise ColabError("Escolha entre 5 e 120 minutos.")
    if not timer_ready():
        raise ColabError("O encerramento automático requer o systemd da sua sessão Linux.")
    account_usage()
    name = f"pz-{label}-{secrets.token_hex(6)}"
    lease = {"name": name, "gpu": gpu, "deadline": int(time.time()) + 60 * minutes, "state": "pending"}
    with lease_lock(name):
        write_lease(lease)
        try:
            schedule(name, minutes)
        except ColabError:
            lease_path(name).unlink(missing_ok=True)
            raise
        try:
            check(colab("new", "-s", name, *([] if gpu == "CPU" else ["--gpu", gpu])),
                  "Falha ao solicitar a VM. Confira as sessões no Colab antes de tentar de novo.")
        except (ColabError, KeyboardInterrupt) as exc:
            lease["state"] = "uncertain"
            write_lease(lease)
            # A lost allocation response can leave an assignment without a local name.
            try:
                stop_locked(name, require_confirmation=True)
            except ColabError:
                pass
            raise exc
        lease["state"] = "ready"
        lease["startedAt"] = int(time.time())
        write_lease(lease)
    return lease


def stop_locked(name: str, *, require_confirmation: bool = False) -> dict:
    lease = read_lease(name)
    if lease is None:
        return {"name": name, "stopped": True}
    result = colab("stop", "-s", name, timeout=70)
    missing = f"Session '{name}' not found." in result.stdout
    if missing and (require_confirmation or lease["state"] != "ready"):
        raise ColabError("Sessão sem identificação confirmada. Confira as sessões no Colab "
                         "antes de descartar este registro.", "verify-remote")
    if not missing:
        check(result, "Encerramento pendente. Tente de novo ou encerre em Gerenciar sessões no Colab.")
    if lease["state"] == "ready":
        now = int(time.time())
        try:
            record_usage(lease, min(now, lease["deadline"]) if missing else now)
        except sqlite3.Error as exc:
            raise ColabError("VM encerrada. Atualize para tentar salvar o tempo de uso.") from exc
    lease_path(name).unlink()
    return {"name": name, "stopped": True}


def stop(name: str) -> dict:
    with lease_lock(name):
        return stop_locked(name)


def reap(name: str) -> dict:
    # Retry across temporary network failures and locks held by another command.
    for attempt in range(6):
        try:
            return stop(name)
        except ColabError as exc:
            if exc.code == "verify-remote" or attempt == 5:
                raise
            time.sleep(20)
    raise AssertionError("reap retry loop exited without a result")


def live_lease(name: str) -> dict:
    lease = read_lease(name)
    if not lease or lease["state"] != "ready" or lease["deadline"] <= time.time():
        raise ColabError("Escolha uma sessão ativa dentro do prazo de encerramento.")
    return lease


def session_status(name: str) -> dict:
    if not read_lease(name):
        raise ColabError("Selecione uma sessão criada pelo PhaseZero.")
    output = check(colab("status", "-s", name), "Sessão indisponível. Atualize a lista no Colab.")
    row = SESSION.search(output)
    if row is None or row[1] != name:
        raise ColabError("Formato do status do Colab não reconhecido.")
    return {"name": name, "hardware": row[2], "shape": row[3], "status": row[5]}


def session_console(name: str) -> None:
    live_lease(name)
    executable = find_tool("colab")
    if not executable:
        raise ColabError("Instale o Google Colab CLI primeiro.", "missing-cli")
    if not sys.stdin.isatty():
        raise ColabError("Abra o console em um terminal interativo.")
    print("Console do Colab. Digite Python ou use ! antes de um comando Bash.", flush=True)
    os.execv(executable, [executable, "repl", "-s", name])


def execute(name: str, file: Path | None, stop_after: bool) -> dict:
    lease = live_lease(name)
    args = ["exec", "-s", name, "--timeout", "0"]
    code = None
    if file is None:
        if lease["gpu"] == "CPU":
            raise ColabError("O diagnóstico NVIDIA requer uma GPU.")
        code = PROBE
    else:
        file = file.resolve(strict=True)
        if not file.is_file() or file.suffix not in SCRIPT_SUFFIXES:
            raise ColabError("Selecione um arquivo .py, .ipynb ou .sh.")
        if file.suffix == ".sh":
            code = "%%bash\n" + file.read_text(encoding="utf-8")
        else:
            args += ["-f", str(file)]
    output, cleanup_error = "", ""
    error = None
    exit_code = 1
    old_signal = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        limit = min(7200, max(1, lease["deadline"] - int(time.time())))
        exit_code, output = run_workload(args, code, limit)
        if oauth_url(output) or "Enter the authorization code:" in output:
            output = ""
            raise ColabError("Conecte sua conta Google novamente.", "login")
    except KeyboardInterrupt:
        stop_after = True
        error = ColabError("Execução interrompida.", "interrupted")
    except ColabError as exc:
        error = exc
    finally:
        try:
            if stop_after:
                stop(name)
        except (ColabError, OSError) as exc:
            cleanup_error = str(exc) if isinstance(exc, ColabError) else "Encerramento pendente. Atualize as sessões."
        finally:
            signal.signal(signal.SIGTERM, old_signal)
    payload = {"output": output, "exit": exit_code, "stopped": stop_after and not cleanup_error,
               "cleanupError": cleanup_error}
    if error:
        payload.update(error=str(error), code=error.code)
    return payload


def model_input(preset: str, files: list[Path]) -> dict:
    limit = colab_models.MODELS[preset]["input_bytes"]
    prompt = sys.stdin.buffer.read(limit + 1)
    if len(prompt) > limit:
        raise ColabError("O pedido excede o limite de texto do perfil.")
    if not prompt.strip():
        raise ColabError("Escreva o pedido para o modelo.")
    if len(files) > 8:
        raise ColabError("Selecione até oito arquivos de texto por pedido.")
    budget = limit - len(prompt)
    attachments = []
    for path in files:
        if not path.is_file():
            raise ColabError("Selecione arquivos regulares para enviar ao Colab.")
        with path.open("rb") as stream:
            raw = stream.read(budget + 1)
        if len(raw) > budget:
            raise ColabError("O pedido e os anexos excedem o limite de texto do perfil.")
        attachments.append({"name": path.name, "text": raw.decode("utf-8")})
        budget -= len(raw)
    return {"prompt": prompt.decode("utf-8"), "files": attachments}


def model_job(preset: str, files: list[Path], session: str | None, minutes: int,
              allow_usage: bool, keep: bool) -> dict:
    if not allow_usage:
        raise ColabError("Confirme o uso de Compute Units e o envio ao Colab (--allow-usage).")
    try:
        request = model_input(preset, files)
    except UnicodeError as exc:
        raise ColabError("Envie um pedido e arquivos de texto em UTF-8.") from exc
    if session:
        if live_lease(session)["gpu"] != preset:
            raise ColabError(f"Selecione uma sessão {preset} para este modelo.")
        if session_status(session)["status"] not in {"IDLE", "READY"}:
            raise ColabError("A sessão selecionada está ocupada. Aguarde o trabalho atual terminar.")
    leaf = f"pz-model-{secrets.token_hex(16)}.json"
    payload = {}
    created = session is None
    attempted_upload = False
    old_signal = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        if created:
            session = start("modelo", preset, minutes)["name"]
        lease = live_lease(session)
        deadline = lease["deadline"] - 20
        if deadline <= time.time():
            raise ColabError("O prazo restante da sessão é curto para iniciar este trabalho.")
        source = Path(colab_models.__file__).read_text(encoding="utf-8")
        source += f"\nremote_model_task({preset!r}, {leaf!r}, {deadline!r})\n"
        code = f"exec(compile({source!r}, '<phasezero-colab-model>', 'exec'), {{}})\n"
        with tempfile.TemporaryDirectory(prefix="model-", dir=state_dir()) as work:
            local_request = Path(work) / "input.json"
            local_response = Path(work) / "output.json"
            local_request.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
            attempted_upload = True
            check(colab("upload", "-s", session, str(local_request), leaf, timeout=40),
                  "Não foi possível enviar o pedido ao Colab.")
            limit = int(deadline - time.time())
            if limit <= 0:
                raise ColabError("O prazo restante da sessão terminou durante o envio.")
            rc, output = run_workload(["exec", "-s", session, "--timeout", "0"], code, limit)
            if oauth_url(output) or "Enter the authorization code:" in output:
                raise ColabError("Conecte sua conta Google novamente.", "login")
            if rc:
                raise ColabError("A VM não concluiu a execução do modelo. Confira o estado da sessão.")
            check(colab("download", "-s", session, leaf, str(local_response), timeout=25),
                  "Não foi possível receber a resposta do Colab.")
            response = json.loads(local_response.read_text(encoding="utf-8"))
            if not isinstance(response, dict) or not (response.get("answer") or response.get("error")):
                raise ColabError("A VM retornou uma resposta inválida.")
            payload = {key: str(response[key]) for key in ("answer", "model", "gpu", "error") if key in response}
    except KeyboardInterrupt:
        payload = {"error": "Trabalho interrompido.", "code": "interrupted"}
    except (ColabError, OSError, ValueError) as exc:
        payload = {"error": str(exc) if isinstance(exc, ColabError) else
                   "Não foi possível ler os arquivos ou a resposta do modelo.",
                   "code": getattr(exc, "code", "error")}
    finally:
        try:
            if session and (payload.get("code") == "interrupted" or
                            (created and (not keep or payload.get("error")))):
                stop(session)
                payload["stopped"] = True
            elif session and attempted_upload:
                result = colab("rm", "-s", session, leaf, timeout=20)
                if result.returncode and "File or directory not found" not in result.stdout:
                    payload["cleanupError"] = "Confira se o arquivo temporário do modelo saiu da VM."
        except (ColabError, OSError) as exc:
            payload["cleanupError"] = str(exc) if isinstance(exc, ColabError) else (
                "Confira o encerramento e os arquivos temporários da VM."
            )
        finally:
            signal.signal(signal.SIGTERM, old_signal)
    if session:
        payload["name"] = session
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    for action in ("status", "install", "sessions"):
        actions.add_parser(action)
    login = actions.add_parser("login")
    login.add_argument("--interactive-only", action="store_true", help=argparse.SUPPRESS)
    usage = actions.add_parser("usage")
    usage.add_argument("--create-shortcut", action="store_true", help=argparse.SUPPRESS)
    actions.add_parser("shortcut", help="Cria o atalho após verificar a conta Google já conectada.")
    create = actions.add_parser("start", help="Solicita VM com prazo obrigatório de encerramento.")
    create.add_argument("--name", default="sessao")
    create.add_argument("--gpu", choices=ACCELERATORS, default="CPU")
    create.add_argument("--minutes", type=int, default=30)
    create.add_argument("--allow-usage", action="store_true", help="Autoriza consumo de Compute Units.")
    actions.add_parser("console", help="Abre o console Python da sessão existente.").add_argument("session")
    for action in ("session", "stop", "probe", "acknowledge", "_reap"):
        actions.add_parser(action).add_argument("session")
    run = actions.add_parser("exec", help="Envia um arquivo local ao runtime selecionado.")
    run.add_argument("session")
    run.add_argument("--file", type=Path, required=True)
    run.add_argument("--stop-after", action="store_true")
    model = actions.add_parser("model", help="Executa um pedido de texto na T4 ou G4. Leia o pedido pelo stdin.")
    model.add_argument("--gpu", choices=tuple(colab_models.MODELS), required=True)
    model.add_argument("--session")
    model.add_argument("--file", type=Path, action="append", default=[])
    model.add_argument("--minutes", type=int, default=30)
    model.add_argument("--allow-usage", action="store_true")
    model.add_argument("--keep", action="store_true", help="Preserva uma VM nova após um pedido bem-sucedido.")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        match args.action:
            case None | "status":
                payload = local_status()
            case "install":
                payload = install()
            case "login":
                executable = find_tool("colab")
                if not executable:
                    raise ColabError("Instale o Google Colab CLI primeiro.", "missing-cli")
                if args.interactive_only:
                    os.execve(executable, [executable, "usage"], cli_env())
                code = subprocess.call([executable, "usage"], env=cli_env())
                if code:
                    return code
                payload = account_usage(create_shortcut=True)
            case "usage":
                payload = account_usage(create_shortcut=args.create_shortcut)
            case "shortcut":
                account_usage()
                payload = {"shortcut": str(install_desktop_shortcut())}
            case "sessions":
                payload = session_list()
            case "start":
                if not args.allow_usage:
                    raise ColabError("Confirme que a conta pode consumir Compute Units (--allow-usage).")
                payload = start(args.name, args.gpu, args.minutes)
            case "session":
                payload = session_status(args.session)
            case "console":
                session_console(args.session)
            case "stop":
                payload = stop(args.session)
            case "probe":
                payload = execute(args.session, None, False)
            case "exec":
                payload = execute(args.session, args.file, args.stop_after)
            case "model":
                payload = model_job(args.gpu, args.file, args.session, args.minutes, args.allow_usage, args.keep)
            case "acknowledge":
                with lease_lock(args.session):
                    lease = read_lease(args.session)
                    if not lease or lease["state"] == "ready":
                        raise ColabError("Este registro precisa de encerramento pelo Colab CLI.")
                    lease_path(args.session).unlink()
                    payload = {"acknowledged": True}
            case "_reap":
                payload = reap(args.session)
        print(json.dumps(payload, ensure_ascii=False), flush=True)
        return int(bool(payload.get("exit") or payload.get("cleanupError") or
                        (payload.get("error") and args.action != "sessions")))
    except (ColabError, OSError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ColabError) else "Não foi possível ler ou executar a operação local."
        print(json.dumps({"error": message, "code": getattr(exc, "code", "error")},
                         ensure_ascii=False), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
