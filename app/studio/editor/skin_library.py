"""Portable, metadata-only personal skin collections. No graphics dependencies."""
import copy
import json
import uuid
from skin_document import validate

FORMAT = 'evrima-skin-library'
LIMIT = 500
MAX_BYTES = 8 * 1024 * 1024
STATUSES = ('Not tested in game', 'Tested in game', 'Needs adjustment')
ALL_COLLECTIONS = 'All collections'
UNFILED = 'Unfiled'


def collection_name(value):
    if not isinstance(value,str) or not value.strip() or len(value.strip())>40 or not value.isprintable():
        raise ValueError('Enter a collection name of 1 to 40 printable characters.')
    name=value.strip()
    if name.casefold() in {ALL_COLLECTIONS.casefold(),UNFILED.casefold()}:
        raise ValueError('Choose a name other than All collections or Unfiled.')
    return name


def collections(rows):
    return sorted({row['collection'] for row in rows if 'collection' in row},key=str.casefold)


def organize(rows, identity, destination, rename=False):
    """Build a validated edit before replacing the live list, including bulk renames."""
    selected=next((r for r in rows if r['id']==identity),None)
    if not selected:raise ValueError('Select a design first.')
    current=selected.get('collection')
    name=collection_name(destination) if destination is not None else None
    if rename and (not current or not name):raise ValueError('Select a named collection to rename.')
    if name:
        existing=next((n for n in collections(rows) if n.casefold()==name.casefold()),None)
        if rename and existing and existing!=current:raise ValueError('That collection name is already in use.')
        if not rename and existing:name=existing
    result=[]
    for row in rows:
        if (row.get('collection')==current if rename else row is selected):
            row=row.copy()
            if name:row['collection']=name
            else:row.pop('collection',None)
        result.append(row)
    encode(result)
    return result


def tags_from_text(text):
    tags = list(dict.fromkeys(t.strip().casefold() for t in text.split(',') if t.strip()))
    if len(tags) > 20 or any(len(t) > 40 or any(ord(c) < 32 for c in t) for t in tags):
        raise ValueError('Use up to 20 comma-separated tags, at most 40 characters each.')
    return tags


def validate_rows(rows):
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise ValueError(f'A library can hold up to {LIMIT} designs.')
    identities = set()
    names = {}
    for row in rows:
        if not isinstance(row, dict) or set(row)-{'collection'} != {'id', 'document', 'favorite', 'tags', 'status', 'notes'}:
            raise ValueError('Invalid library entry.')
        if 'collection' in row:
            name=collection_name(row['collection'])
            if name!=row['collection'] or names.setdefault(name.casefold(),name)!=name:
                raise ValueError('Use consistent spelling for each collection.')
        identity = row['id']
        if not isinstance(identity, str) or not identity or len(identity) > 80 or identity in identities:
            raise ValueError('Library identities must be unique nonempty strings.')
        identities.add(identity)
        validate(row['document'])
        if type(row['favorite']) is not bool or row['status'] not in STATUSES:
            raise ValueError('Invalid favorite or test status.')
        tags = row['tags']
        if not isinstance(tags, list) or not all(isinstance(t, str) and t and ',' not in t for t in tags) or tags_from_text(','.join(tags)) != tags:
            raise ValueError('Invalid library tags.')
        if not isinstance(row['notes'], str) or len(row['notes']) > 4000:
            raise ValueError('Test notes must be at most 4,000 characters.')
    return rows


def encode(rows):
    data = dict(format=FORMAT, version=1, designs=copy.deepcopy(validate_rows(rows)))
    # Version 1 readers require exact design fields but tolerate top-level
    # extensions. Keep memberships separate so older readers can open skins.
    mapping={r['id']:r.pop('collection') for r in data['designs'] if 'collection' in r}
    if mapping:data['collections']=mapping
    if len((json.dumps(data, indent=2, allow_nan=False) + '\n').encode('utf-8')) > MAX_BYTES:
        raise ValueError('Library exceeds 8 MB. Save a smaller collection.')
    return data


def encode_collection(rows, name):
    """Create a complete library from one collection, independent of UI filters."""
    name=collection_name(name)
    members=[row for row in rows if row.get('collection')==name]
    if not members:
        raise ValueError('Choose a named collection with at least one design.')
    # The encoder derives its ID map only from members. Never copy the parent
    # library's membership table, path, or editor settings into a shared file.
    return encode(members)


def decode(text):
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise ValueError('Library exceeds 8 MB.')
    data = json.loads(text)
    if not isinstance(data, dict) or data.get('format') != FORMAT or data.get('version') != 1:
        raise ValueError('Choose a Skin Studio library JSON file.')
    rows=validate_rows(data.get('designs'))
    mapping=data.get('collections',{})
    if not isinstance(mapping,dict) or set(mapping)-{r['id'] for r in rows}:
        raise ValueError('Invalid collection membership.')
    for row in rows:
        if 'collection' in row:raise ValueError('Unexpected collection field in a design.')
        if row['id'] in mapping:row['collection']=mapping[row['id']]
    encode(rows)
    return rows


def add_documents(rows, documents):
    result = copy.deepcopy(rows)
    for doc in documents:
        result.append(dict(id=uuid.uuid4().hex, document=copy.deepcopy(validate(doc)),
                           favorite=False, tags=[], status=STATUSES[0], notes=''))
    encode(result)
    return result


def matching(rows, query='', favorites=False, status='All statuses'):
    terms = query.casefold().split()
    return [r for r in rows if (not favorites or r['favorite']) and
            (status == 'All statuses' or r['status'] == status) and
            all(t in ' '.join((r['document']['name'], r['document']['species'],
                              *r['tags'], r['notes'],r.get('collection',''))).casefold() for t in terms)]
