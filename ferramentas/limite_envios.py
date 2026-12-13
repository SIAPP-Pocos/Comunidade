"""
Limite de pacotes por pessoa por dia (workflow "receber pacote").

Desligado por padrão. Para ligar, crie a variável do repositório LIMITE_PACOTES_POR_DIA (Settings › Secrets and
variables › Actions › Variables) com o número de pacotes que cada pessoa pode enviar em 24 horas (ex.: 5). Vazio ou 0
desliga. Quem é da organização ou colaborador do repositório não tem limite.

A conta é feita pela posição da issue: a issue passa do limite se, nas 24 horas que terminam nela, a mesma pessoa
abriu mais pacotes do que o limite (contando esta). Assim, o resultado é o mesmo em qualquer momento que o robô rode.

Uso:  python ferramentas/limite_envios.py issue.json issues_do_autor.json LIMITE
Códigos de saída: 0 dentro do limite (ou limite desligado); 3 passou do limite (motivo em stdout).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta

MARCA = "<!-- siapp-pacote"
SEM_LIMITE = {"OWNER", "MEMBER", "COLLABORATOR"}


def _quando(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def limite_de(texto: str | None) -> int:
    try:
        n = int(str(texto or "").strip() or 0)
    except ValueError:
        return 0
    return max(n, 0)


def passou(issue: dict, do_autor: list[dict], limite: int) -> tuple[bool, int]:
    """(passou do limite?, quantos pacotes a pessoa abriu nas 24 h até esta issue, contando esta)."""
    if limite <= 0 or issue.get("author_association") in SEM_LIMITE:
        return False, 0
    login = (issue.get("user") or {}).get("login")
    fim = _quando(issue["created_at"])
    inicio = fim - timedelta(hours=24)
    n = 0
    for i in do_autor:
        if i.get("pull_request") is not None or (i.get("user") or {}).get("login") != login:
            continue
        if MARCA not in (i.get("body") or ""):
            continue
        quando = _quando(i["created_at"])
        if inicio < quando < fim or (quando == fim and i.get("number", 0) <= issue.get("number", 0)):
            n += 1
    return n > limite, n


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__)
        return 1
    with open(argv[1], encoding="utf-8") as f:
        issue = json.load(f)
    with open(argv[2], encoding="utf-8") as f:
        do_autor = json.load(f)
    limite = limite_de(argv[3])
    excedeu, n = passou(issue, do_autor, limite)
    if excedeu:
        print(f"Você já enviou {n} pacotes nas últimas 24 horas, e o limite é de {limite} por dia. "
              "Espere um dia e envie de novo pelo SIAPP: nada do que você fez se perde.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
