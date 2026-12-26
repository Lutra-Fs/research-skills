"""Project facts in SQLite; external files have an explicit publication boundary."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import fcntl
import json
import sqlite3
import uuid

import acquisition as acq
from acquisition import normalize_citation, normalize_text
from net import file_sha256, redact_for_output

SCHEMA_VERSION = 1
READ_ONLY_BUSY_TIMEOUT = 2.0
SCHEMA = '''
CREATE TABLE records (
 id TEXT PRIMARY KEY, doi TEXT, entity_key TEXT, selection TEXT NOT NULL DEFAULT 'unselected'
 CHECK(selection IN ('unselected','selected','excluded')), reason TEXT,
 citation TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX records_doi ON records(doi);
CREATE TABLE searches (
 id TEXT PRIMARY KEY, query TEXT NOT NULL, filters TEXT NOT NULL,
 providers TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT NOT NULL);
CREATE TABLE hits (
 id INTEGER PRIMARY KEY, search_id TEXT NOT NULL REFERENCES searches(id),
 record_id TEXT NOT NULL REFERENCES records(id), provider TEXT NOT NULL,
 rank INTEGER NOT NULL, metadata TEXT NOT NULL);
CREATE TABLE attempts (
 id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES records(id), action TEXT NOT NULL,
 started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}');
CREATE TABLE files (
 id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES records(id), path TEXT NOT NULL,
 sha256 TEXT NOT NULL, size INTEGER NOT NULL, accepted_by TEXT NOT NULL,
 validation TEXT NOT NULL, attempt_id TEXT REFERENCES attempts(id), created_at TEXT NOT NULL,
 UNIQUE(record_id,path,sha256));
'''


class Error(Exception):
    def __init__(self, message, code=2, kind='invalid_input'):
        super().__init__(message)
        self.code, self.kind = code, kind


def now():
    return datetime.now(timezone.utc).isoformat()


def uid(prefix):
    return prefix + '-' + uuid.uuid4().hex[:16]


def dump(value):
    return json.dumps(redact_for_output(value), ensure_ascii=False, allow_nan=False, separators=(',', ':'))


@contextmanager
def writer_lock(root):
    """The kernel releases flock on process exit; there is no stale-lock override."""
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise Error('Project directory must already exist')
    with (root / '.literature.lock').open('a') as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error('Another command is writing this project; run write commands one at a time (select and acquire accept several IDs in one call)', 75, 'lock_busy')
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class Project:
    def __init__(self, root, *, create=False, writable=False, database_path=None, memory=False):
        self.root = Path(root).expanduser().resolve()
        self.path = Path(database_path) if database_path else self.root / 'literature.sqlite'
        if not self.root.is_dir():
            raise Error('Project directory must already exist')
        existed = False if memory else self.path.exists()
        if not memory and self.path.is_symlink():
            raise Error('Project database must not be a symlink', 3, 'integrity')
        if not existed and not create:
            raise Error('No literature.sqlite found; import citations or run a project search first')
        mode = 'rwc' if create else 'rw' if writable else 'ro'
        # Writers hold the project flock, so they fail fast; readers only ever contend with a
        # writer's brief commit, which a short busy timeout absorbs instead of raising "database is locked".
        self.db = (sqlite3.connect(':memory:', timeout=0) if memory
                   else sqlite3.connect(self.path.as_uri() + '?mode=' + mode, uri=True,
                                        timeout=READ_ONLY_BUSY_TIMEOUT if mode == 'ro' else 0))
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        if not existed:
            with self.db:
                self.db.executescript('BEGIN;\n' + SCHEMA + f'PRAGMA user_version={SCHEMA_VERSION};\nCOMMIT;')
        if self.db.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
            self.db.close()
            raise Error('Unsupported database schema; use a matching runtime', 3, 'schema_version')

    def close(self):
        self.db.close()

    def rows(self, sql, params=()):
        return [dict(r) for r in self.db.execute(sql, params)]

    def get(self, rid):
        row = self.db.execute('SELECT * FROM records WHERE id=?', (rid,)).fetchone()
        if row is None:
            matches = self.rows("SELECT records.* FROM records, json_each(records.citation, '$.legacy_ids') alias WHERE alias.value=?", (rid,))
            if len(matches) != 1:
                raise Error(f'Unknown or ambiguous record ID: {rid}')
            row = matches[0]
        return {**json.loads(row['citation']), 'id': row['id'], 'request_id': row['id'],
                'selection': row['selection'], 'selection_reason': row['reason']}

    def selected_ids(self, ids=(), *, selected=False, all_records=False):
        if ids:
            result = list(dict.fromkeys(ids))
            for rid in result:
                self.get(rid)
            return list(dict.fromkeys(self.get(rid)["id"] for rid in result))
        if not (selected or all_records):
            raise Error('Specify record IDs, --selected, or --all')
        query = 'SELECT id FROM records' + (" WHERE selection='selected'" if selected else '') + ' ORDER BY id'
        result = [r[0] for r in self.db.execute(query)]
        if not result:
            raise Error('The explicit selection contains no records')
        return result

    def put(self, row, *, preserve_id=True):
        citation = normalize_citation(row)
        # Query-derived/operational fields never become a second source of state.
        for field in ('status','validation','attempts','file_path','error','last_attempted_at','alternate_pdf_urls','alternate_candidates',
                      'selection','selection_reason','full_text_status','latest_attempt'):
            citation.pop(field, None)
        provider_ids = list(row.get('provider_ids') or [])
        if not preserve_id and row.get('source') and row.get('id'):
            provider_ids.append({'provider':row['source'], 'id':str(row['id'])})
        citation['provider_ids'] = provider_ids
        if not (citation.get('title') or citation.get('doi') or citation.get('isbn')):
            raise Error('A citation requires a title, DOI, or ISBN')
        supplied = next((str(row[k]) for k in ('id','request_id','canonical_id','candidate_id') if row.get(k)), None) if preserve_id else None
        rid = supplied or uid('rec')
        # A DOI identifies a publication, not necessarily a requested excerpt.
        entity = dump([citation.get(k) for k in ('item_type','edition','pages','chapter_number')]
                      + [normalize_text(citation.get('title')) if citation.get('item_type') == 'chapter' else None])
        existing = self.db.execute('SELECT * FROM records WHERE id=?', (rid,)).fetchone()
        if existing:
            old = json.loads(existing['citation'])
            if ((old.get('doi') and citation.get('doi') and old['doi'] != citation['doi'])
                or (existing['entity_key'] != entity)
                or (not old.get('doi') and not citation.get('doi') and normalize_text(old.get('title')) != normalize_text(citation.get('title')))):
                raise Error(f'Record ID conflicts with a different publication or excerpt: {rid}')
        elif citation.get('doi'):
            existing = self.db.execute('SELECT * FROM records WHERE doi=? AND entity_key=? ORDER BY created_at LIMIT 1', (citation['doi'],entity)).fetchone()
        if not existing:
            for identity in provider_ids:
                found = self.db.execute("SELECT records.* FROM records, json_each(records.citation, '$.provider_ids') p WHERE json_extract(p.value,'$.provider')=? AND json_extract(p.value,'$.id')=? AND entity_key=?", (identity['provider'],identity['id'],entity)).fetchone()
                if found and not (found['doi'] and citation.get('doi') and found['doi'] != citation['doi']):
                    existing = found
                    break
        if existing:
            rid = existing['id']
            old = json.loads(existing['citation'])
            aliases = set(old.get('legacy_ids', [])) | set(citation.get('legacy_ids', []))
            if supplied and supplied != rid:
                aliases.add(supplied)
            # Never silently replace project decisions or erase richer metadata with an empty hit.
            merged = dict(old)
            for key, value in citation.items():
                if key in ('id','request_id','selection','selection_reason'):
                    continue
                if key == 'candidate_urls':
                    merged[key] = list(dict.fromkeys(old.get(key, []) + value))
                elif not merged.get(key) and value is not None:
                    merged[key] = value
            merged['provider_ids'] = [json.loads(v) for v in dict.fromkeys(dump(v) for v in old.get('provider_ids',[]) + provider_ids)]
            merged['legacy_ids'] = sorted(aliases)
            citation = merged
            self.db.execute('UPDATE records SET citation=?, updated_at=? WHERE id=?', (dump(citation),now(),rid))
        else:
            selection = row.get('selection', 'unselected')
            if selection not in ('unselected','selected','excluded'):
                raise Error('Invalid selection value')
            citation['request_id'] = rid
            citation['id'] = rid
            self.db.execute('INSERT INTO records VALUES (?,?,?,?,?,?,?,?)',
                            (rid,citation.get('doi'),entity,selection,row.get('selection_reason'),dump(citation),now(),now()))
        return rid

    def file_rows(self, rid=None, *, check=True):
        data = self.rows('SELECT * FROM files' + (' WHERE record_id=?' if rid else '') + ' ORDER BY created_at', (rid,) if rid else ())
        for row in data:
            row['validation'] = json.loads(row['validation'])
            path = self.file_path(row['path'])
            row['exists'] = path.is_file()
            row['file_path'] = str(path)
            if check:
                self.check_registered_file(row)
        return data

    def check_registered_file(self, row):
        """Assess current bytes without rewriting an attachment or its attestation."""
        row['availability'] = 'missing'
        row['original_hash_matches'] = False
        row['current_sha256'] = None
        if not row['exists']:
            return
        path = Path(row['file_path'])
        try:
            before = path.stat()
            if before.st_size > acq.MAX_PDF_BYTES:
                row['availability'] = 'unverified'
                row['availability_error'] = f'Local PDF exceeds the {acq.MAX_PDF_BYTES}-byte validation limit'
                return
            current_hash = file_sha256(path)
            row['current_sha256'] = current_hash
            row['original_hash_matches'] = current_hash == row['sha256']
            if row['original_hash_matches']:
                # The accepted original bytes have not changed; reuse their evidence.
                row['availability'] = 'available' if row['validation'].get('accepted') else 'unverified'
            else:
                # A trusted-source attestation applies to the original bytes, not
                # to a different file later placed at the same path. Recheck identity.
                checked = acq.validate_pdf(path, self.get(row['record_id']))
                checked['accepted'] = bool(checked['valid'] and checked['identity_match'])
                checked['identity_status'] = 'matched' if checked['identity_match'] else 'unconfirmed'
                checked['accepted_by'] = 'document_identity' if checked['accepted'] else None
                row['current_validation'] = checked
                row['availability'] = ('available' if checked['accepted'] else
                                       'unverified' if checked['valid'] else 'invalid')
                if checked.get('sha256') not in (None, current_hash):
                    row['availability'] = 'unverified'
                    row['availability_error'] = 'File changed while validating; original file preserved'
            after = path.stat()
            snapshot = lambda stat: (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            if snapshot(before) != snapshot(after):
                row['availability'] = 'unverified'
                row['availability_error'] = 'File changed while validating; original file preserved'
        except OSError as exc:
            row['availability'] = 'unverified'
            row['availability_error'] = f'Local file unreadable ({type(exc).__name__}); original file preserved'

    def file_path(self, stored):
        path = Path(stored).expanduser()
        if path.is_absolute():
            return path
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise Error('Relative file path escapes the project',3,'integrity')
        return resolved

    def stored_path(self, path):
        path = Path(path).resolve()
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)

    def start(self, rid, action, details=None):
        aid = uid('attempt')
        with self.db:
            self.db.execute('INSERT INTO attempts VALUES (?,?,?,?,?,?,?)',
                            (aid,rid,action,now(),None,'running',dump(details or {})))
        return aid

    def finish(self, aid, status, details):
        with self.db:
            self.db.execute('UPDATE attempts SET status=?, ended_at=?, details=? WHERE id=?',
                            (status,now(),dump(details),aid))

    def available(self, rid):
        return [f for f in self.file_rows(rid) if f['availability'] == 'available']

    def view(self, rid):
        row = self.get(rid)
        rid = row['id']
        files = self.file_rows(rid)
        row['full_text_status'] = ('available' if any(f['availability'] == 'available' for f in files) else
                                   'unverified' if any(f['availability'] == 'unverified' for f in files) else
                                   'invalid' if any(f['availability'] == 'invalid' for f in files) else 'missing')
        recent = self.rows('SELECT id,action,status,started_at,ended_at FROM attempts WHERE record_id=? ORDER BY started_at DESC LIMIT 1', (rid,))
        row['latest_attempt'] = recent[0] if recent else None
        return row
