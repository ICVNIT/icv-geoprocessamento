"""Biblioteca de referências recebidas. Scripts são texto, nunca código executado."""
import hashlib
import json
from pathlib import Path

DIRECTORY = Path(__file__).with_name('script_library')


def entries():
    return json.loads((DIRECTORY / 'inventory.json').read_text(encoding='utf-8'))


def script(identifier):
    row = next((r for r in entries() if r['id'] == identifier), None)
    if not row:
        raise ValueError('Script não encontrado na biblioteca.')
    path = DIRECTORY / (row['id'] + '.txt')
    if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
        raise ValueError('O script da biblioteca foi alterado.')
    return path, row
