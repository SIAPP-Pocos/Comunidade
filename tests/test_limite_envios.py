"""Limite de pacotes por pessoa por dia (ferramentas/limite_envios.py): desligado por padrão."""
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "ferramentas"))
import limite_envios as le  # noqa: E402

MARCA = "<!-- siapp-pacote id=abcdefgh partes=1 sha256=" + "0" * 64 + " -->"


def _i(n, hora, login="maria", corpo=MARCA, assoc="NONE", **extra):
    return {"number": n, "created_at": f"2026-12-13T{hora}:00Z", "user": {"login": login}, "body": corpo,
            "author_association": assoc, **extra}


def test_desligado_quando_vazio_ou_zero():
    assert le.limite_de("") == 0 and le.limite_de(None) == 0 and le.limite_de("0") == 0 and le.limite_de("x") == 0
    assert le.limite_de(" 5 ") == 5
    issues = [_i(n, f"{n:02d}:00") for n in range(1, 20)]
    assert le.passou(issues[-1], issues, 0) == (False, 0)


def test_conta_so_os_pacotes_da_pessoa_nas_24_horas():
    issues = [_i(n, f"{n:02d}:00") for n in range(1, 8)]                   # 7 pacotes no mesmo dia
    issues += [_i(20, "01:30", login="joao"), _i(21, "02:30", corpo="pergunta"), _i(22, "03:30", pull_request={})]
    assert le.passou(issues[4], issues, 5) == (False, 5)                    # o 5º ainda passa
    assert le.passou(issues[5], issues, 5) == (True, 6)                     # o 6º não
    ontem = _i(30, "10:00")
    ontem["created_at"] = "2026-12-12T00:30:00Z"                           # mais de 24 h antes do 7º
    assert le.passou(issues[6], issues + [ontem], 5) == (True, 7)


def test_mantenedor_nao_tem_limite():
    issues = [_i(n, f"{n:02d}:00", assoc="OWNER") for n in range(1, 10)]
    assert le.passou(issues[-1], issues, 1) == (False, 0)


def test_main_sai_com_3_e_explica(tmp_path, capsys):
    import json
    issues = [_i(n, f"{n:02d}:00") for n in range(1, 4)]
    (tmp_path / "i.json").write_text(json.dumps(issues[-1]))
    (tmp_path / "a.json").write_text(json.dumps(issues))
    assert le.main(["x", str(tmp_path / "i.json"), str(tmp_path / "a.json"), "2"]) == 3
    assert "limite é de 2" in capsys.readouterr().out
    assert le.main(["x", str(tmp_path / "i.json"), str(tmp_path / "a.json"), ""]) == 0
