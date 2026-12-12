"""One validated idle clip per species, loaded only on selection."""
from pathlib import Path
import json
from skin_idle import IdleClip

HERE = Path(__file__).resolve().parent


class AnimationLibrary:
    def __init__(self):
        self.data = json.loads((HERE/'animation-catalog.json').read_text(encoding='utf-8'))
        if self.data['format'] != 'evrima-studio-animations-1':
            raise ValueError('Unsupported animation catalog')
        self.key = self.clip = None

    def choices(self, species):
        return self.data['models'][species]['clips']

    def load(self, species, mesh, mesh_hash, selection=None):
        model = self.data['models'][species]
        selection = selection or model['default']
        key = (species, id(mesh), selection)
        if key != self.key:
            if model['mesh_sha256'] != mesh_hash:
                raise ValueError('Animations were indexed for a different model')
            row = next((r for r in model['clips'] if r['id'] == selection), None)
            if row is None:
                raise ValueError('Animation does not belong to this dinosaur')
            if row.get('cache') != 'studio-idle':
                raise ValueError('This edition requires a Studio idle clip')
            clip = IdleClip(mesh, row)
            self.clip, self.key = clip, key
        return self.clip
