"""Files like the ones people and other tools make."""

import io
import json

from openpyxl import Workbook


def xlsx(*abas):
    """A workbook with the sheets given as (name, rows)."""
    livro = Workbook()
    livro.remove(livro.active)
    for nome, linhas in abas:
        aba = livro.create_sheet(nome)
        for linha in linhas:
            aba.append(linha)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def quadro_do_trello(**mudancas):
    quadro = {
        "name": "Estúdio Norte",
        "lists": [
            {"id": "l2", "name": "Fazendo", "pos": 2, "closed": False},
            {"id": "l1", "name": "Ideias", "pos": 1, "closed": False},
            {"id": "l3", "name": "Aprovação", "pos": 3, "closed": False},
            {"id": "l4", "name": "Pronto", "pos": 4, "closed": False},
            {"id": "l5", "name": "Antigos", "pos": 5, "closed": True},
        ],
        "members": [{"id": "m1", "fullName": "Bia Lima"}, {"id": "m2", "fullName": "Caio Reis"}],
        "customFields": [
            {"id": "f1", "name": "Valor", "type": "number"},
            {"id": "f2", "name": "Origem", "type": "list", "options": [{"id": "o1", "value": {"text": "Indicação"}}]},
            {"id": "f3", "name": "Pago", "type": "checkbox"},
        ],
        "checklists": [
            {
                "idCard": "c1",
                "name": "Entrega",
                "pos": 1,
                "checkItems": [
                    {"name": "Publicar", "pos": 2, "state": "incomplete"},
                    {"name": "Revisar", "pos": 1, "state": "complete"},
                ],
            }
        ],
        "cards": [
            {
                "id": "c1", "name": "Site da padaria", "desc": "Com loja", "idList": "l2", "pos": 1, "closed": False,
                "labels": [{"name": "Urgente", "color": "red"}, {"name": "", "color": "green_dark"}],
                "idMembers": ["m1", "m2"], "due": "2026-03-05T01:30:00.000Z", "dueComplete": False,
                "attachments": [
                    {"name": "layout.png", "url": "https://trello.example/layout.png", "isUpload": True},
                    {"name": "Referência", "url": "https://example.com/ref", "isUpload": False},
                ],
                "customFieldItems": [
                    {"idCustomField": "f1", "value": {"number": "1500.5"}},
                    {"idCustomField": "f2", "idValue": "o1", "value": None},
                    {"idCustomField": "f3", "value": {"checked": "true"}},
                ],
            },
            {"id": "c2", "name": "Logo", "desc": "", "idList": "l4", "pos": 1, "closed": False, "due": None, "dueComplete": True},
            {"id": "c3", "name": "Folheto antigo", "idList": "l1", "pos": 2, "closed": True},
            {"id": "c4", "name": "Campanha antiga", "idList": "l5", "pos": 1, "closed": False},
        ],
        "actions": [
            {
                "type": "commentCard", "date": "2025-02-02T10:00:00.000Z", "memberCreator": {"fullName": "Caio Reis"},
                "data": {"text": "Aprovado", "card": {"id": "c1"}},
            },
            {
                "type": "commentCard", "date": "2025-01-01T10:00:00.000Z", "memberCreator": {"fullName": "Bia Lima"},
                "data": {"text": "Segue o layout", "card": {"id": "c1"}},
            },
            {"type": "updateCard", "data": {"card": {"id": "c1"}}},
        ],
    }  # fmt: skip
    return json.dumps({**quadro, **mudancas}).encode()
